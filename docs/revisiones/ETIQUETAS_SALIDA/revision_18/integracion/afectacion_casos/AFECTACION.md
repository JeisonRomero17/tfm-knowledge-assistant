# Qué casos anteriores pueden verse afectados por r4-r7 (y por M2)

Fecha: 2026-11-05. Análisis sin llamadas (`analizar_afectacion.py` → `afectacion.json`) sobre la batería integrada
(`../ejecucion/salida`, código `congelado_r3`). Un cambio de versión no basta para repetir un caso: hay que mostrar que recorre el
código cambiado.

## Qué cambió

| Versión | Fichero | Efecto real |
|---|---|---|
| r4 | `analysis_state_service.py` | **Prompt del intérprete** +849 caracteres (siempre que se llama) y comprobación de un único ámbito (solo actúa con ≠ 1 ámbito ejecutado) |
| r5 | `analysis_state_service.py` | Diagnóstico solo si hay un ámbito no ejecutado con salidas; el texto de las demás correcciones es idéntico |
| r6 | `planner_service.py`, `orchestrator_service.py` | Corrección solo si un paso `sql_query` tiene el fragmento ausente o no literal; mensaje de fallo |
| r7 | `sql_operation_facts_service.py` | Hechos: solo un CASE con residuo comparado con una constante |

## Comprobación por caso

| Caso | Intérprete (r4) | Ámbitos | r5 se activa | r6 se activa | Hechos r7 = r6 | Llama a la comprobación por regla | Validado después de r4 |
|---|---|---|---|---|---|---|---|
| C3 Monday | **no** | — | no | no (sin SQL) | sin SQL | no | no |
| C4 RAG | **no** | — | no | no (sin SQL) | sin SQL | no | no |
| E3b, Cobalto por estado | **sí** | 1 | no | no | **sí**, sin CASE | no | **no** |
| C1, Atlas, recuento | **sí** | 1 | no | no | **sí**, sin CASE | no | **no** |
| C2, Boreal, recuento | **sí** | 1 | no | no | **sí**, sin CASE | no | **no** |
| C5a, listado | sí | 1 | no | no | **sí**, sin CASE | no | sí: r5 y r6 por HTTP |
| C5b, total | sí | 1 | no | no | **sí**, sin CASE | no | sí: r5 y r6 por HTTP |
| E6 | sí | — | — | — | — | **sí** | sí: r7 por HTTP, 3/3 |

- **Prompt del planificador:** el vigente está contenido en todos los prompts grabados; no cambió.
- **Prompt del intérprete en E3b, C1 y C2:** el enviado más el bloque de r4 es **exactamente** el vigente.
- **Hechos:** comparados con la copia de r6 (`comparacion_m1/hechos_r6/`). Para Atlas y Boreal se usó el esquema de Cobalto: basta
  para esta comparación, porque el cambio de r7 no depende del esquema y sus SQL no tienen CASE.

## Conclusión por caso

| Caso | ¿Repetir? | Justificación |
|---|---|---|
| **C3, C4** | **No** | No llaman al intérprete ni generan SQL. La única línea nueva que recorren (`sql_fragment_defects`) no hace nada sin pasos SQL y su prompt no cambió |
| **C5a, C5b** | **No** | Ya pasaron con r5 y r6, y r7 no cambia sus hechos (sin CASE) |
| **E6** | **No** (por versión) | Ya pasó 3/3 con r7. Solo M2 obligaría a medirlo otra vez |
| **E3b** | **Sí, una vez (recomendado)** | Su única exposición es el prompt de r4, pero ese bloque habla justo de atributos que «muestran, **agrupan** o etiquetan», y E3b es el único caso que agrupa por una columna de la propia entidad. Es, además, el único que usa la generación relacionada sin documentación. ≈ 0,05 USD |
| **C1, C2** | **Opcional** | Misma exposición, pero la misma forma que C5b (recuento filtrado de una entidad), que ya pasó con el prompt nuevo. C2 es otro dominio, y el contrato no depende del dominio. Riesgo residual bajo; ≈ 0,05 USD cada uno, si se quiere cubrir todo con el código final |

**Sobre el riesgo:** el análisis descarta efectos del código determinista, no la variabilidad del modelo: E3b, C1 y C2 reciben un
prompt distinto y esa reacción solo se puede medir en real. Tampoco mide estabilidad: ningún caso se ha repetido para eso.

## M2

M2 cambiaría únicamente la salida de `DocumentaryRuleReview`. **Solo E6 y los controles documentales la usan.** E3b y C1-C5 tienen
`sin_llamadas_documentales` como criterio y no la llaman, así que M2 no obliga a repetirlos, y E3b se puede validar antes o después
de M2 sin mezclar efectos.
