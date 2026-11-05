# Comparación del modelo de generación y reparación SQL (2026-11-01): resultado

Autorización: una comparación; ≤ 12 llamadas; ≤ 1,50 USD; sin reintentos; sin revisor; sin cambios de prompts ni
producción. Congelado en `congelado/` (código, peticiones, plan con huellas, criterios en `comparar.py`); las
peticiones de generación y reparación se reconstruyeron con el código de producción y son idénticas a las
llamadas 6 y 12 de E3a. Diferencias declaradas: brazo `mini` = parámetros originales (gpt-5.4-mini, sin
`reasoning` ni `max_output_tokens`); brazo `sol` = gpt-6.1-sol, `reasoning` medium y `max_output_tokens` 32 000.
Evaluador calibrado antes de llamar: SQL 01 de E2 → correcto; candidato 2 de E3a → incorrecto; sin SQL → `sin_sql`.

## Resultado (completo: 12/12 llamadas, **0,1558 USD**)

| Brazo | Generación | Reparación |
|---|---|---|
| gpt-5.4-mini | 0/3 correctos (3 incorrectos) | 0/3 correctos (3 incorrectos) |
| gpt-6.1-sol medium | **3/3 correctos** | **3/3 correctos** |

Ninguna evaluación no concluyente ni `sin_sql`.

| Candidato | Barrera | Datos actuales | Matriz UTC | Matriz Lima | Complementos UTC / Lima | Identidad y casos sin agente | Contraejemplos E2 fallidos |
|---|---|---|---|---|---|---|---|
| mini generación 1 | ok | iguales | 30 | 23 | 7 / 5 | Lima: no | C1-C5 |
| mini generación 2 | **rechazo** | iguales | 27 | 24 | 7 / 5 | sí | C1-C4, X_cierre_posterior |
| mini generación 3 | **rechazo** | iguales | 30 | 23 | 7 / 5 | Lima: no | C1-C5 |
| mini reparación 1-3 | **rechazo** (las 3) | iguales | 30 | 23 | 7 / 5 | Lima: no | C1-C5 |
| sol generación 1-3 | ok | iguales | 30 | 30 | 7 / 7 | sí | ninguno |
| sol reparación 1-3 | ok | iguales | 30 | 30 | 7 / 7 | sí | ninguno |

Coste por llamada: mini 0,0022-0,0034 USD (2-4 s); Sol 0,053-0,062 la primera de cada petición y ≈ 0,006 las
siguientes con caché (6-7 s). Las dos reparaciones de Sol 1 y 2 devolvieron el mismo SQL.

## Lectura (evidencia limitada)

Sobre **estas dos peticiones** y con tres repeticiones, gpt-5.4-mini no produjo ningún candidato correcto (sin la
zona horaria en todos; además, la barrera de CASE rechazó 5 de 6) y gpt-6.1-sol medium produjo seis correctos
con las mismas entradas. Es consistente con el diagnóstico del estudio (entradas suficientes, incumplimiento del
modelo), pero **no prueba una causa general**: dos peticiones, una pregunta, tres repeticiones y un esfuerzo de
razonamiento distinto entre brazos (mini sin `reasoning`).

## Observación que afecta a una E3 posterior (no corregida)

Los SQL de Sol fijan la zona convirtiendo el instante actual —`(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')`, comparado
con las fechas sin zona registradas en UTC— en lugar de convertir cada columna. Es equivalente y no depende de la
sesión (matriz 30/30 en ambas zonas), pero `temporal_context` lo describe literalmente como columnas sin zona
aplicada (9-10 referencias) y no registra que el instante actual se convirtió. Un revisor que lea esos hechos podría
rechazar por error esta forma correcta en un flujo real. No se ha cambiado nada; sería un punto a decidir antes de
una nueva E3.

## Decisiones pendientes (no aplicadas)

1. Hacer configurable el modelo de generación y reparación (una etapa más en `llm_config`, valor por defecto
   gpt-5.4-mini) — cambio de producción.
2. Si se hace, decidir antes cómo describen los hechos la forma «instante actual convertido a UTC» (para no inducir
   un rechazo falso) y probarlo offline con estos candidatos.
3. Una nueva E3 con el revisor actual, con autorización y presupuesto propios.

Gasto real acumulado: 8,35 + 0,16 = **8,51 USD**. E3 no se repitió; E4 y la integración sin autorizar.
