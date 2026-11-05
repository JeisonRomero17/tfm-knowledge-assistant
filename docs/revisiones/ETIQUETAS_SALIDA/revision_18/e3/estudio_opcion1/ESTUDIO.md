# E3 — estudio offline de la generación y la reparación (opción 1)

Fecha: 2026-11-01. Sin llamadas de pago; producción sin cambios; E3 no se repite. Fuentes: las peticiones y
respuestas grabadas de E3a (`../ejecucion/salida/e3a/`, llamadas 4, 6 y 12); `estudiar_entradas.py` reproduce
los hallazgos (`hallazgos.json`).

## 1. Qué recibieron

| | Generación (llamada 6) | Reparación (llamada 12) |
|---|---|---|
| Modelo | gpt-5.4-mini | gpt-5.4-mini |
| Regla «…se interpretan en UTC» en `dependency_context` (texto completo de la evidencia) | sí | sí |
| Esquema con `created_at`/`closed_at` `timestamp without time zone` | sí | sí |
| `documentary_predicate_reviews` (revisión de predicados, llamada 4) | 4 citas: prioridad, HIGH, 8 horas, desigualdad estricta; **no incluye la regla UTC** (la revisión sí la recibió) | igual |
| Defecto UTC comunicado | — | sí: en `validation_error`, 2.º de 5 defectos documentales, con el motivo «No fija UTC… PostgreSQL interpreta created_at con la zona de sesión, que el ejecutor no garantiza» |
| Prompt de sistema | idéntico en ambas; **0 menciones** de zona horaria, UTC o AT TIME ZONE; permite expresiones nativas y CURRENT_TIMESTAMP | igual |
| Instrucción de reparación | — | «Corrige el defecto concreto de validation_error…» (en singular), conservar contrato, filtros y campos |

## 2. Clasificación

**1. Defecto demostrado al preparar o transmitir las entradas: no encontrado.** La regla UTC llegó completa a
ambas peticiones en la evidencia documental, el esquema declara los tipos sin zona y la reparación recibió el
defecto con su motivo. `documentary_predicate_reviews` es parcial, pero por diseño (la revisión de predicados solo
clasifica la aplicabilidad) y no sustituye a la evidencia, que también se envía; no está demostrado que
desviara a nadie.

**2. Instrucciones insuficientes o contradictorias: ninguna contradicción encontrada; dos posibles
insuficiencias, no demostradas como causa:**
- nada en las instrucciones dice que las reglas documentales de interpretación de datos (como una zona horaria)
  se apliquen a las columnas, ni que `documentary_predicate_reviews` sea un resumen de aplicabilidad y no la lista
  de reglas;
- la instrucción de reparación habla de «el defecto concreto» en singular cuando `validation_error` enumeraba seis
  (la barrera y cinco documentales). La reparación sí corrigió varios a la vez, así que esta redacción no impidió
  corregir más de uno.

**3. Incumplimiento del modelo pese a recibir información suficiente: demostrado.** La generación tenía la regla
y los tipos y no aplicó zona a ninguna de sus 4 referencias de cálculo. La reparación tenía además el defecto
explícito y corrigió la etiqueta «Sin asignar» reutilizada, el cierre posterior al instante de referencia, la
creación posterior en cerrados y los indeterminados (4 de los 5 defectos documentales y la barrera), pero **no** la
zona (16 referencias de cálculo sin zona). Los registros solo permiten comprobar que lo omitió; **no permiten saber
por qué**.

## 3. Recomendación mínima

Las entradas eran suficientes. Antes de tocar instrucciones (cuyo efecto tampoco está demostrado), medir si el
modelo de generación y reparación es el cuello de botella con un experimento acotado sobre **las mismas
peticiones grabadas**, manteniendo el revisor actual sin cambios. Si el resultado lo respalda, hacer configurable
ese modelo (cambio pequeño de producción: una etapa más en `llm_config`, valor por defecto gpt-5.4-mini, sin otra
modificación). Sin reglas de Cobalto, sin forzar UTC en todas las consultas, sin más reintentos.

## 4. Experimento propuesto (no implementado ni ejecutado)

**Comparación acotada del modelo de generación y reparación sobre las peticiones de E3a.**

- Peticiones: la de generación (llamada 6) y la de reparación (llamada 12), **idénticas byte a byte** salvo el
  modelo (y `reasoning` para Sol); el formato estructurado se reconstruye con el código de producción y se exige que
  la entrada coincida con la grabada.
- Brazos: gpt-5.4-mini (control, el actual) y gpt-6.1-sol medium; 3 repeticiones de cada petición por brazo →
  **12 llamadas**. Sin reintentos; salida ≤ 32 000 tokens; las respuestas no se encadenan (cada reparación parte del
  candidato grabado).
- Oráculo determinista, sin revisor LLM (no se llama al revisor documental; no se modifica): autorización de tablas
  y barrera de CASE de producción; hechos de producción con zona aplicada a todas las referencias de cálculo;
  matriz de 30 casos 30/30 en UTC y America/Lima, los 15 contraejemplos de E2 y los datos actuales frente a la
  referencia independiente v6 (solo lectura).
- Criterio fijado antes: un candidato es correcto si cumple todo el oráculo. Se considera que el modelo es el
  cuello de botella si Sol logra ≥ 2/3 en generación y ≥ 2/3 en reparación y mini ≤ 1/3 en ambas; si ambos brazos
  fallan, la causa no es (solo) el modelo y se estudiarían las instrucciones del §2; si ambos aciertan, la
  variabilidad del generador explica E3a.
- Sin parada intermedia (las 12 llamadas son independientes); se detiene solo por límite de llamadas o presupuesto.

| | |
|---|---|
| Llamadas | máximo **12** (6 mini, 6 Sol) |
| Peor caso por llamada | mini ≈ 0,18 USD (salida 32 000); Sol ≈ 0,56-0,58 USD |
| Esperado | mini ≈ 0,008-0,011 por llamada; Sol ≈ 0,08-0,10 → **≈ 0,6-0,7 USD** |
| **Tope** | **1,50 USD** |
| Sin coste | reconstrucción de las peticiones, oráculo y lectura de la base |

Después, solo si el resultado lo respalda y lo autorizas: modelo configurable para generación y reparación y una
nueva E3 con el revisor actual.

Gasto real acumulado: **8,35 USD** (sin cambios). E4 y la integración sin autorizar.
