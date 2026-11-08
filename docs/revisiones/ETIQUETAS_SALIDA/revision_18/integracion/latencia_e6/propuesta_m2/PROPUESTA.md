# M2: salida compacta de la comprobación por regla (propuesta; NO implementada)

Fecha: 2026-11-05. Sin llamadas de pago ni cambios en `backend/`. Sustituye a `../PROPUESTA_M2.md`, que se conserva como registro y
solo tenía estimaciones. El prototipo de esta carpeta (`prototipo_m2.py`) no es código de producción.

## Objetivo y alcance

**Problema medido:** la comprobación por regla es ≈ 46 % del tiempo de E6 (38-43 s en la medición con r7, 53 s de media en las 29
respuestas grabadas), con ≈ 5.500 tokens de salida. Solo ≈ 430 son razonamiento.

**Alcance:** únicamente la salida de `DocumentaryRuleReview`. No cambian las reglas, la petición (salvo el texto de `CHECK_PROMPT` y el
esquema), `resolve_sql_refs` ni `decide`. **Solo E6 y los controles documentales usan esta llamada** (`../../afectacion_casos/AFECTACION.md`).

## Qué sobra hoy (comprobado en el código)

| Campo | ¿Lo usa `decide`? | Peso en la salida | Propuesta |
|---|---|---|---|
| `summary` | **no**, en ningún sitio | ≈ 2 % | Quitar |
| `reason` en `implemented` | **no** | ≈ 8-17 % | Vacío |
| `candidate_id` en cada referencia | solo para comprobar que es este candidato; la petición tiene uno | ≈ 6,5 % | Una vez por respuesta |
| `code` repetido entre reglas (43,5 referencias de media, 18,2 distintas) | sí, pero se resuelve igual una sola vez | ≈ 12-24 % | Tabla de evidencias |
| `reason` en `not_implemented`, `not_applicable`, `undetermined` | **sí** | — | **Se conserva obligatorio** |
| Estado por regla y por afirmación | **sí** | — | **Se conserva obligatorio** |

## Cambio de contrato

```jsonc
// Hoy
{"rules": {"R12": {"status": "implemented",
                   "sql_lines": [{"candidate_id": "sql-…", "line_from": 13, "line_to": 14, "code": "c.created_at IS NOT NULL"}],
                   "reason": "Las ramas exigen…"}},
 "exhaustive_assertions": {"A1": {"status": "none", "sql_lines": [], "situation": "", "reason": "…"}},
 "summary": "…"}

// Propuesta
{"sql_candidate_id": "sql-…",
 "evidence": [{"id": "E1", "line_from": 13, "line_to": 14, "code": "c.created_at IS NOT NULL"}],
 "rules": {"R12": {"status": "implemented", "evidence_ids": ["E1"], "reason": ""}},
 "exhaustive_assertions": {"A1": {"status": "none", "evidence_ids": [], "situation": "", "reason": "…"}}}
```

- **`rules`:** sigue teniendo una propiedad **obligatoria por regla** (`R<n>`), con `additionalProperties: false`. Una regla sin decidir
  sigue siendo imposible en el esquema, y `decide` la bloquearía igualmente.
- **`evidence`:** lista sin repetidos, porque el esquema estricto no admite claves dinámicas.
- **El orden importa:** `evidence` va antes de `rules`, así que el modelo enumera el código antes de decidir. Es un cambio real en cómo
  responde, y por eso se mide.

### Código que cambiaría

| Fichero | Cambio |
|---|---|
| `documentary_rule_check_service.py` | `check_format`; las frases de `CHECK_PROMPT` sobre `sql_lines`; `check_rules` llama a un nuevo `expand_review` antes de `decide`; contadores en `[SQL DOCUMENTARY RULE CHECK]` |
| `decide`, `_resolve`, `resolve_sql_refs` | **Sin cambios** |
| `soporte_citas_sql.py` y sus dobles | Las respuestas simuladas pasan a la forma compacta |

Esfuerzo: pequeño-medio. Revertirlo es deshacer `check_format`, el prompt y una llamada.

## Cómo se preserva la trazabilidad

`expand_review` convierte la respuesta a la forma que ya recibe `decide`, de modo que todas las comprobaciones siguen siendo el mismo código:

| Garantía | Cómo se conserva | Comprobado |
|---|---|---|
| Decisión por regla | Propiedad obligatoria en el esquema; regla ausente → «sin decisión» | sí |
| Referencia verificable | Cada `evidence_id` se expande a `{candidate_id, line_from, line_to, code}` y lo resuelve `resolve_sql_refs` por lexemas | sí |
| Otro candidato | El id único se copia a cada referencia; uno obsoleto invalida todas | sí |
| Id inexistente o duplicado | La decisión queda sin referencias y `decide` la bloquea | sí |
| `implemented` sin evidencia | Bloquea, como hoy | sí |
| Código inexistente o solo en un literal | Lo rechaza `resolve_sql_refs` | sí |
| `not_implemented` sin evidencia | No es un defecto del SQL: «Negación documental sin evidencia» | sí |
| Motivos en los demás estados | Sin motivo bloquea, como hoy | sí |
| Motivos de rechazo o incertidumbre | Se copian tal cual al error que recibe la reparación | sí, palabra por palabra |

**Lo único que se pierde:** el texto explicativo de `implemented`. Ningún control ni la reparación lo usan, pero hoy ayuda a leer los
registros a mano; queda el código citado por cada regla.

## Comprobado sin llamadas

**`simular_m2.py`, sobre las 29 respuestas reales grabadas desde la integración** (V1, V2, H1, comparación M1 v2, control de fechas y
medición con r7):

| | Resultado |
|---|---|
| `decide` idéntico tras compactar y expandir | **29/29** (errores del SQL y de la revisión, palabra por palabra) |
| Decisiones, referencias y motivos exigidos idénticos | **29/29** |
| Referencias a otro candidato, defectos o evidencias sin uso | 0 |

| Variante | Cambio | Caracteres | Tokens estimados (de 5.527) |
|---|---|---|---|
| A | `candidate_id` una vez, sin `summary` | −13 % | ≈ 4.860 (−12 %) |
| **B** | A + tabla de evidencias | **−38 %** (−30 a −49) | **≈ 3.570 (−35 %)** |
| **C** | B + `reason` vacío en `implemented` | **−51 %** (−41 a −64) | **≈ 2.910 (−47 %)** |

`prueba_prototipo_m2_offline.py`: **11/11**, con el `decide` de producción: equivalencia en B y C, motivos exactos, negativos de la tabla
anterior y esquema estricto (exige todas las reglas y afirmaciones, sin crecer apreciablemente).

**Estimación (no medida):** tiempo proporcional a la salida → de 53 s a ≈ 34 s (B) o ≈ 28 s (C) por comprobación, y ≈ −0,013 a −0,026 USD.

## Riesgos

**Lo anterior prueba que el adaptador conserva la trazabilidad, no que el modelo responda igual.** Es una respuesta grabada convertida; el
modelo real escribirá otra cosa.

| Riesgo | Por qué | Cómo se detecta |
|---|---|---|
| **El texto visible hace de razonamiento** (el principal) | Solo ≈ 430 tokens de razonamiento: quitar `reason` en `implemented` puede quitarle dónde pensar regla a regla, o trasladarlo a razonamiento (sin ahorro) | Controles R24 y R22; tokens de razonamiento por brazo |
| **Evidencia genérica** | Con una tabla es más cómodo citar el mismo fragmento grande en muchas reglas. Una referencia acredita procedencia, no apoyo semántico: `decide` no lo detectaría | Controles; `code` medio por evidencia y citas por evidencia |
| **Enumerar antes de decidir** | Puede anclar la evidencia y dejar sin citar lo que descubra al decidir | Evidencias inválidas o sin uso; `implemented` sin evidencia |
| **Más no concluyentes** | Cambia cómo razona sobre los hechos; podría revertir lo logrado por M1 | SQL exacto H1 aceptado o no |

**Por eso se comparan B y C:** B no quita texto de razonamiento; C ahorra más, pero asume más riesgo.

## Plan de pruebas (cuando se autorice)

**1. Sin llamadas** (al implementar):
- **Suite encadenada:** equivalencia sobre las 29 respuestas, todos los negativos de arriba, esquema estricto, `check_rules` con doble y
  fijación de que `decide` no cambia.
- **Regresión completa** (hoy 1305) y mutantes uno a uno: aceptar un id inexistente, no copiar el candidato, permitir regla sin decisión,
  aceptar `reason` vacío en otros estados.

**2. Comparación del revisor** (de pago; con el arnés de `comparacion_m1`):
- **Candidatos:** H1 exacto, control R24 (`CTRL_resuelto_como_cerrado`) y control R22 (`CTRL2_cierre_futuro`). No hace falta repetir el
  contrato actual: ya tiene 3 repeticiones de cada uno.
- **Variante:** solo **B**, 3 repeticiones. **9 llamadas.**
- **Criterios fijados de antemano:**
  - H1 aceptado **3/3**;
  - R24 y R22 `not_implemented` **3/3** en su control;
  - **0 aceptaciones falsas** (una detiene la ejecución);
  - 0 evidencias inválidas.
- **Métrica intermedia, no criterio de éxito por sí sola:** tokens de salida frente a la media grabada.
- **Presupuesto orientativo:** tope ≈ 2,00 USD; esperado ≈ 0,5-0,8 USD; ≈ 5-8 min. Se presentará el exacto antes de ejecutar.

**3. E6 completo por HTTP** con B: 3 ejecuciones, ≈ 0,5-0,7 USD; su presupuesto se presentará aparte. **Aquí se decide M2**, con:
- **exactitud:** contraste v6 completo;
- **latencia total** de la petición, informando la velocidad del proveedor (89-140 tokens/s) para no atribuirle a M2 lo que no es suyo;
- **reparaciones:** aceptación inicial o 2.º intento, junto con la forma del 1.er SQL.

Si B cumple, C (quitar también `reason` en `implemented`) se valoraría después, por separado.

## Qué no se propone

- Quitar `code`, o relajar `resolve_sql_refs` o `decide`.
- Agrupar reglas o saltarse alguna.
- Acortar nombres de claves: ahorro incierto, peor legibilidad.
- **Que el backend numere de antemano las condiciones del SQL** para citarlas por id: ahorraría más y evitaría copias erróneas, pero es
  otro diseño, más amplio. Se puede valorar después si M2 se queda corto.

## Actualización del diseño de comparación (2026-11-08)

El plan de pruebas anterior comparaba con medias grabadas. **Lo sustituye** la comparación intercalada de `../../../cierre_pre_mediciones/PLAN_CIERRE_ALCANCE.md`: control contemporáneo, entradas iguales, bloques intercalados y tokens, tiempo del revisor y tiempo completo medidos por separado. El histórico solo es contexto.

## Decisión (2026-11-05)

- **M2 queda como siguiente mejora, en una rama separada,** después de cerrar la revisión 18. No se implementa ni se ejecuta todavía.
- **Se empieza evaluando B,** que conserva las explicaciones por regla. C no se evalúa por ahora.
- **La reducción de tokens es una métrica intermedia:** también hay que medir latencia total, exactitud y reparaciones.
