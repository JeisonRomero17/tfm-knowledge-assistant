# Continuación V1 → V2 con caché parcial (opción b), 2026-11-05: resultado

**Autorización:** una ejecución; como máximo 40 llamadas por turno y 80 en total; tope efectivo conjunto de
2,00 USD. V2 solo si V1 pasaba todos sus criterios. Sin cambios de código, modelos ni criterios. Sin repeticiones.

**Antes de ejecutar:**
- huellas del arnés iguales a las preparadas (`validar_integrado.py` `81ad0cfe…`, `continuar_v1v2.py` `fdf85948…`,
  `repetir_v1v2.py` `971c7a9e…`);
- backend idéntico a `referencia_r4`;
- las 2 filas de reglas, vigentes y congeladas con su md5 completo (`congelado/indice.json`):
  - 524322 v2, `70248f1de64910582f79724489875473`;
  - 524330 v6, `2334fa27658956f457a52a465212da86`.

**Evidencia:** `salida/` (por turno: peticiones y respuestas, log, `reglas_solicitadas.json`, `cache_reglas.json`,
contraste, matriz y SQL ejecutado), `salida/resumen.json` y `consola.txt`.

## Resultado: V1 y V2 pasan todos sus criterios

| | V1 (E6) | V2 (E6, otra conversación) |
|---|---|---|
| Criterios | 20/20 | 21/21 |
| Estado | `success`, sin pasos fallidos | `success`, sin pasos fallidos |
| Llamadas | 12 | 14 |
| Coste | 0,3031 USD | 0,3586 USD |
| Duración | 139 s | 174 s |

### Exactitud del SQL (contraste con la referencia independiente v6, solo lectura)

En los dos turnos:
- datos actuales iguales a la referencia;
- matriz 30/30 en UTC y en America/Lima;
- los 15 contraejemplos de E2;
- complementos 7/7;
- identidad conservada en las dos zonas;
- comprobación documental por regla aceptada; sin escritura en la base.

Resultado de ambos turnos: Luis Mendoza 4, Diego Salazar 3, José Castro 3; sin asignar, 0.

Los SQL de V1 y V2 difieren en la forma de las guardas de fechas, pero son equivalentes según el contraste.

### Respuesta publicada

En los dos turnos se publicó una respuesta (`respuesta_contiene_cada_fila`) con las tres filas, el caso «sin
asignar» y el SLA de 8 horas aplicado.

### Páginas: extraídas y reutilizadas

| | Solicitadas | En caché antes | Extraídas | Filas nuevas |
|---|---|---|---|---|
| V1 | 295216 v2, 524330 v6, 98518 v3 | 524330 | **295216 (12 reglas), 98518 (8 reglas)**: una vez cada una, al 1.er intento, con `gpt-6.1-sol` | 295216, 98518 |
| V2 | 524322 v2, 524330 v6, 98518 v3 | **todas** | **ninguna**: 0 `RuleExtraction`, 0 líneas de extracción | ninguna |

- **Reutilización completa demostrada en V2** (`reutilizacion_completa_sin_extraccion`).
- **Las páginas recuperadas cambiaron entre turnos** (V1: 295216; V2: 524322). No impidió la demostración: 524322
  ya estaba guardada desde la ejecución anterior, y su fila se reutilizó con la misma huella. No hubo que distinguir
  entre cambio de páginas y defecto de caché, porque ninguna página solicitada faltaba.
- En V2 las reglas se pidieron dos veces, una por cada candidato SQL, y las seis peticiones salieron de la caché.

### Persistencia

`documentary_rules` pasó de 2 a 4 filas:

| Fila | md5 | Origen |
|---|---|---|
| 524322 v2 | `70248f1d…` | previa, sin cambios |
| 524330 v6 | `2334fa27…` | previa, sin cambios |
| 295216 v2 | `b02ac97a…` | nueva, V1 |
| 98518 v3 | `23758202…` | nueva, V1 |

- Las cuatro, con el contrato vigente y `gpt-6.1-sol`. V2 dejó las filas idénticas.
- `conversation_turns`: de 382 a 384, un turno guardado por conversación (V1 y V2).
- Estructuras (36), `monday_pending_queries` (42), datos de negocio y Confluence: sin cambios.

### Llamadas y coste

- **26 llamadas, todas completadas:** 14 mini y 12 Sol. Ningún 429 ni respuesta incompleta.
- **Coste real: 0,6616 USD**, igual al imputado por la guarda, porque no hubo fallos.
- Lejos del tope (2,00 USD; 80 llamadas).
- **Gasto real acumulado: ≈ 10,88 USD.**

## Observaciones (diagnóstico, no criterios)

- **V2 usó la única reparación.**
  - La primera comprobación por regla terminó con `review_errors: 7`, `sql_errors: 0`: «Revisión no concluyente»,
    con unidades marcadas `undetermined` sobre la exclusión de casos con fechas ausentes o inconsistentes.
  - El revisor de operación citó `null_propagation.status=unknown`.
  - La reparación reescribió las guardas de fechas y la segunda comprobación lo aceptó sin errores.
  - **Coste:** 4 llamadas más (≈ 0,13 USD) en un SQL que el revisor no acusó de ningún defecto. Es la variabilidad ya
    conocida del revisor documental, no un fallo de caché.
- **V1:** un único ámbito al primer intento, sin `SINGLE_POPULATION_ERROR` ni correcciones de síntesis.
- **Limitación declarada por la extracción:** r12 de 295216 tiene una remisión no resuelta («el procedimiento de
  reapertura autorizada»). Se registra como limitación y no bloquea.

## Limitación conocida, documentada sin corregir (decisión del 2026-11-05)

- **El revisor documental puede declarar «Revisión no concluyente» sobre un SQL que no acusa de ningún defecto,** como
  en la primera comprobación de V2 (`review_errors: 7`, `sql_errors: 0`).
- **Efectos:**
  - consume la única reparación, con ≈ 4 llamadas y ≈ 0,13 USD más;
  - si la reparación tampoco convence al revisor, el paso SQL falla de forma controlada y no se publica un recuento.
- **No hay riesgo de exactitud:** el bloqueo es conservador y el SQL aceptado pasó el contraste completo.
- **No se añaden cambios** por esta limitación. Las alternativas de diseño siguen siendo las de `revision_18/PLAN.md`
  y `revision_17/README.md` §19.

## Alcance

Es una sola ejecución, no una medida de estabilidad. Queda demostrado, en real:
- la extracción parcial (solo las páginas que faltaban);
- la persistencia;
- la reutilización completa desde la base, sin llamadas de extracción;
- con la exactitud de E6 intacta.

No se corrigió ni se repitió nada. Los otros siete casos no se ejecutaron. Sin commit y sin fusión con `main`.
