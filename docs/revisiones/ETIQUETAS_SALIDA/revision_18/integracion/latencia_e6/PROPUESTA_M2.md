# M2: reducir la salida de la comprobación por regla (solo propuesta; no implementada)

> **Sustituida por `propuesta_m2/PROPUESTA.md`** (2026-11-05), con simulación sobre las respuestas grabadas. Se conserva como registro.

**Base medida** (`desglose_salida_revisor.py` → `desglose_salida_revisor.txt`, 5 respuestas grabadas de V1, V2 y H1):
- **Tamaño:** ≈ 14.400-15.600 caracteres y ≈ 5.000-5.600 tokens por respuesta (≈ 2,8 caracteres por token, por el
  JSON).
- **Duración:** la salida explica casi toda la duración de la llamada (≈ 90-130 tokens/s).

| Parte de la respuesta | % del total |
|---|---|
| Estructura JSON (claves `status`, `sql_lines`, `candidate_id`, `line_from`, `line_to`, `code`, `reason`; llaves) | 33,3 % |
| `code` copiado en cada referencia | 32,8 % (**12-24 %** de la respuesta es `code` repetido entre reglas: 41-47 referencias, solo 13-21 distintas) |
| `reason` | 22,6 % (en reglas `implemented`, 1.300-2.600 caracteres, aunque el contrato no lo exige) |
| `candidate_id`, repetido en cada referencia (16 caracteres; la petición tiene un único candidato) | 6,5 % |
| `summary` | 2,3 % |
| Afirmaciones de exhaustividad | ≈ 1,6 % |

## Qué se conserva siempre

- **Cobertura por regla:** una decisión obligatoria por cada `R<n>` y por cada afirmación `A<n>`; el esquema estricto
  sigue exigiendo todas las propiedades.
- **Referencias verificables:** cada evidencia apunta a líneas y a código del candidato, y el backend la resuelve
  con `resolve_sql_refs`, sin cambios en su rigor.
- **Motivos de rechazo e incertidumbre:**
  - `not_implemented` exige evidencia y motivo;
  - `undetermined` y `not_applicable` exigen motivo;
  - las reglas de `decide` (revisión 17) no cambian.

## Cambios propuestos, de menor a mayor riesgo

| # | Cambio | Ahorro estimado (sobre las respuestas grabadas) | Riesgo y salvaguarda |
|---|---|---|---|
| P1 | **Quitar `candidate_id` de cada referencia** y ponerlo una vez en la respuesta (o que lo inyecte el backend, porque la petición tiene un único candidato) | ≈ 6-7 % | **Bajo.** La protección contra referencias de otro candidato se mantiene: el backend comprueba el `candidate_id` único de la respuesta, o lo fija él |
| P2 | **`reason` vacío en `implemented`:** el prompt lo pide así y `decide` no lo exige; en `not_implemented`, `undetermined` y `not_applicable` sigue obligatorio | ≈ 8-17 % (el `reason` de las reglas implementadas) | **Bajo-medio.** La justificación de `implemented` es su evidencia, que se sigue resolviendo. Se pierde texto explicativo que hoy no usa ninguna regla determinista |
| P3 | **Tabla de evidencias compartida:** `evidence: {E1: {line_from, line_to, code}, …}` una vez, y en cada regla `evidence_ids: ["E1", …]` en lugar de `sql_lines` | ≈ 12-24 % (el `code` repetido) + parte de la estructura | **Medio.** Cambia el contrato y `decide`: cada `evidence_id` debe existir y resolverse con `resolve_sql_refs`, y uno inexistente bloquea como hoy una referencia inválida. Es la forma de la revisión 17 (`evidence = [{evidence_id, sql_lines}]`), sin sus listas por unidad |
| P4 | **`summary` opcional o limitado** a una frase | ≈ 1-2 % | **Bajo.** Ninguna decisión lo usa |
| P5 | **`reason` acotado** (una frase, sin copiar la regla) en `not_applicable` | ≈ 2-4 % | **Bajo.** Sigue siendo obligatorio |

**No se propone:**
- recortar las decisiones (cada regla debe decidirse);
- relajar `resolve_sql_refs`;
- quitar `code` (la referencia debe seguir siendo verificable);
- acortar los nombres de las claves (ahorro incierto con el tokenizador y peor legibilidad del contrato).

## Estimación conjunta (hipótesis)

- **P1 + P2 + P3 + P4:** ≈ 30-45 % menos de salida.
- **Tiempo:** si el tiempo sigue siendo proporcional a la salida, ≈ −15-25 s por comprobación, y el doble en las
  peticiones con reparación.
- **Coste:** ≈ −0,015-0,025 USD por comprobación.
- **No está medido:**
  - cuánto se acorta realmente la salida;
  - si la tasa de no concluyentes cambia con un contrato más compacto (puede empeorar o mejorar).

## Implementación y validación (cuando se autorice)

- **Código:** `check_format`, el prompt `CHECK_PROMPT`, `decide` (mapear `evidence_ids` → referencias), los
  fixtures de `soporte_citas_sql`, las salidas reales fijadas por SHA-256 (que habría que convertir con un ayudante,
  como se hizo con M17), pruebas negativas (id inexistente, evidencia no resoluble, `implemented` sin evidencia,
  `not_implemented` sin motivo) y mutantes.
- **Comparación en real** con el mismo arnés de `comparacion_m1/`: mismas peticiones, contrato actual frente a
  compacto, midiendo tokens, segundos, concluyentes y rechazos.
- **Orden recomendado:** después de M1, para no mezclar efectos.
