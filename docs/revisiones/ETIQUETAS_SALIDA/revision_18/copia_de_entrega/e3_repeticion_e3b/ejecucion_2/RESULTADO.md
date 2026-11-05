# 2.ª repetición única de E3b (2026-11-03): resultado

**Estado registrado: E3b APROBADA en esta ejecución (6/6).** Es una ejecución única; no mide la variabilidad. Riesgo
pendiente: ver «Riesgo pendiente: campo `aggregate`» al final.

Autorización: una ejecución con `repeticion_e3b/congelado_r2`, ≤ 15 llamadas y ≤ 1,00 USD; criterios, modelos,
aislamiento y paradas de `PREPARACION_2.md`; sin reintentos del SDK; solo la reparación de producción. E3a no se
repite.

Antes de llamar se comprobó que el código coincidía con `congelado_r2`, que las páginas estaban en su versión y que
la referencia no había cambiado.

Evidencia en `salida/`: `e3b/entradas.jsonl`, `e3b/llamadas.jsonl` (sin claves), `e3b/log.txt`,
`e3b/respuesta.json` y `resumen.json`; la consola está en `consola.txt`. Sin cambios de código ni de criterios.

## Resultado: pasa los 6 criterios

| Criterio | Resultado |
|---|---|
| sin error | sí |
| estado `success` | sí |
| sin paso fallido | sí |
| sin llamadas documentales | sí |
| resultado igual a la referencia | sí |
| la respuesta contiene cada fila | sí |

**Coste real: 0,0596 USD**, en 8 llamadas (1 Sol, 7 mini), sin reparación ni corrección de síntesis. Gasto real
acumulado: **9,15 USD**.

| # | Formato | Modelo | USD |
|---|---|---|---|
| 1 | QueryPlan | gpt-5.4-mini | 0,0062 |
| 2 | AnalysisChange | gpt-5.4-mini | 0,0046 |
| 3 | AnalysisStateReview | gpt-5.4-mini | 0,0041 |
| 4 | AuthorizedOutputPlan | gpt-5.4-mini | 0,0031 |
| 5 | RelatedSQLGenerationResult | gpt-6.1-sol (medium) | 0,0299 |
| 6 | SQLCriteriaReview | gpt-5.4-mini | 0,0022 |
| 7 | SQLOperationReview | gpt-5.4-mini | 0,0044 |
| 8 | SynthesisGeneration | gpt-5.4-mini | 0,0051 |

## SQL ejecutado y filas

```sql
SELECT c.status, COUNT(*) AS case_count
FROM support.cases AS c
WHERE c.priority = 'HIGH'
GROUP BY c.status;
```

- Vía: SQL completo.
- Ambas revisiones lo aceptaron y se ejecutó sin reparación.
- Filas: CLOSED 2, IN_PROGRESS 4, OPEN 4. Son **iguales a la referencia congelada** (`SELECT status, COUNT(*) …
  GROUP BY status`).

## Síntesis: publicada, con citas válidas

> Hay **10** casos de prioridad HIGH en total en Cobalto, distribuidos así por estado:
> - CLOSED: 2
> - IN_PROGRESS: 4
> - OPEN: 4

- **Declaraciones de valores** (aceptadas al primer intento):
  - 2, 4 y 4: `evidence_value` con `field=case_count` y filas 0, 1 y 2, la columna real;
  - 10: `derivation` `sum` de las tres celdas `case_count`, que el backend recalcula.
- Una operación, con su cita literal de la pregunta, vinculada a `step_1_sql`.
- Sin `[SYNTHESIS CORRECTION]`: la ayuda de columnas de la opción 1 no llegó a usarse en esta ejecución.

## Observaciones (no son fallos)

- **El plan de salida tuvo una tercera forma.** Mini declaró `group_by` y `count_target=other`, y marcó el campo
  `status` como `derivation=aggregate`. Cualquiera de las dos primeras basta para elegir SQL completo.
  `grouping_dimensions` no registró dimensión, porque excluye los campos `aggregate` (métricas o alias de métrica).
- **Consecuencia:** con un plan `count_target=rows`, sin `group_by` y con la dimensión marcada como `aggregate`, el
  backend no la detectaría por sí mismo y elegiría la vía estructurada. Sería el mismo fallo controlado de la 2.ª
  E3 (no respondible, sin cifras inventadas). No se ha ajustado nada; queda como límite conocido de la opción 1.
- **Tres ejecuciones de la misma pregunta dieron tres planes distintos** (sin `group_by`; con `group_by` y citas
  amplias; con `group_by` y campo `aggregate`). La variabilidad del plan de salida no está medida.

## Qué queda validado y qué no

- **Validado una vez,** con estos datos y este código, en el flujo de consulta: la pregunta sin documentación
  (E3b), de principio a fin, con el SQL igual a la referencia y una respuesta publicada con citas verificadas. Se
  suma a E3a (2.ª E3, 14/14).
- **No validado:**
  - la robustez frente a la variabilidad del plan y de la síntesis;
  - el caso del campo `aggregate` descrito arriba;
  - la ingesta y persistencia de estructuras y reglas;
  - E4, la integración y el frontend.

E3a no se repitió. E4 y la integración siguen sin autorizar. La base activa y Confluence solo se leyeron.

## Riesgo pendiente: campo `aggregate` (sin corregir, por decisión)

- **Qué:** `grouping_dimensions` excluye los campos con `derivation=aggregate`, porque son métricas o alias de
  métrica. Si el plan de salida marca como `aggregate` un campo que en realidad es una dimensión (aquí,
  `support.cases.status`), el backend no lo detecta como agrupación.
- **Cuándo importa:** solo si además el plan no declara `group_by`, `count_target` es `none` o `rows`, el campo
  usa columnas de la entidad base y no hay otra señal de SQL completo. Con un único campo `aggregate`, la regla de
  la métrica simple acepta incluso columnas con `count_target=rows`. Entonces se elige la vía estructurada.
- **Efecto esperado:** el mismo fallo controlado de la 2.ª E3. El generador declara la pregunta no respondible y
  no se inventan cifras. No hay un aprobado falso: el criterio de filas lo detectaría.
- **Observado:** en esta ejecución, el plan con el campo `aggregate` también declaró `group_by` y
  `count_target=other`, y se eligió SQL completo. El riesgo no se ha materializado en ninguna ejecución real.
- **Opciones, no aplicadas:**
  1. tratar como dimensión un campo `aggregate` con columnas cuando el plan agrega por filas y hay más de un campo
     o ese campo no puede ser el argumento de `COUNT(*)`;
  2. exigir al plan de salida que separe métrica y dimensión.

  Las dos requieren tu decisión. La 1 puede cambiar la vía de conteos simples con alias de columna, hoy
  estructurados.
- **Estado:** pendiente; código sin cambios.
