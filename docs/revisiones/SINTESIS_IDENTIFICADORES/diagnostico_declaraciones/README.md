# D20: diagnóstico de las declaraciones de valores

Estado a 2026-10-29. D20 sigue **corregido parcialmente; probado localmente;
fallido en real** (una ejecución). En esta etapa **no** se cambian la
validación, los prompts ni el número de intentos. Solo se añade un diagnóstico
optativo y pruebas que caracterizan el fallo.

## 1. Observaciones

### Ejecución real (repetición de la pregunta 2 tras la revisión 3 de D13)

Hecha por el usuario, una vez, en una conversación nueva. La evidencia es el
informe del usuario; el log de esa ejecución **no** está guardado en el
repositorio.

- **D13:** la exclusión se separó en su propia key y el SQL se ejecutó
  correctamente.
- **D20:** `synthesis_validation_error`.

| Intento | Defectos (`[SYNTHESIS CORRECTION]`) |
|---|---|
| 1 | `value_undeclared` en `answer_values[1..5]:identifier` |
| 2 | solo `value_undeclared` en `answer_values[0]:number` |

Frente a la ejecución anterior (`../README.md`), el intento 2 ya no tiene
`claim_not_single_value`: los estados dejaron de declararse como valores y
no queda ningún identificador sin declarar. Sigue sin declarar un número.

### Cómo se construye y entrega `answer_values` (código, `synthesis_service.py`)

1. **Se calcula sobre el cuerpo del intento 1:** `_answer_values(generation.answer)`
   aplicado a la generación rechazada. Es el mismo extractor que valida
   (retira los marcadores `^\s*\d+[.)]\s+` de lista numerada).
2. **Se entrega en el JSON de corrección** con `position`, `text` y `kind`,
   junto a `allowed_evidence_ids`, `step_evidence_ids` y los mensajes de
   `value_claim_issues`. Esos mensajes solo nombran los valores sin declarar
   (en esta ejecución, los cinco identificadores); el "5" aparece en
   `answer_values`, pero no en los mensajes.
3. **La corrección no lleva el cuerpo anterior ni sus `value_claims`.** La
   entrada es el prompt original más el JSON. La instrucción pide "generar
   nuevamente la respuesta completa" y, a la vez, "conservar las
   declaraciones válidas", que el modelo no ve
   (`CorrectionInputTests`).
4. **El intento 2 se valida sobre su propio cuerpo.** `answer_values` se
   recalcula, así que `answer_values[0]` del intento 2 es el primer valor del
   cuerpo **nuevo**. No tiene por qué ser el "5" del intento 1.
5. **El emparejamiento es por valor, no por posición.** Una declaración cubre
   todas las apariciones del mismo valor tipado (por ejemplo, un marcador
   "5." no retirado queda cubierto por el "5" declarado).

Conclusión de la revisión: **sí**, el modelo puede cambiar el cuerpo en la
corrección e introducir valores nuevos. Nada lo impide ni lo registraba.

## 2. Hipótesis (sin confirmar)

Reproducción local con la validación real y filas sintéticas
(`verificar_diagnostico_declaraciones.py`):

| Hipótesis | Firma del intento 2 | ¿Coincide? |
|---|---|---|
| **A.** Mismo cuerpo; declara los cinco identificadores y omite el "5" | `value_undeclared answer_values[0]:number` | **Sí** |
| **B.** El cuerpo corregido introduce un número nuevo antes del "5" (p. ej., un desglose por estado); declara el "5" y los identificadores, no el nuevo | `value_undeclared answer_values[0]:number` | **Sí** |
| C. Numeración no retirada por el extractor (`**1.**`) | cuatro `value_undeclared` (posiciones 1, 3, 5, 7) | No |

**A y B producen exactamente la misma firma.** Los registros actuales (códigos
y posiciones) no permiten distinguirlas, y puede haber otras compatibles. No
se presenta ninguna como causa.

Para A, una explicación posible es que el modelo no declare el "5" porque los
mensajes solo señalan los identificadores, o porque el prompt limita
`question_parameter`. Es una conjetura: no se ha observado.

## 3. Diagnóstico optativo (`SYNTHESIS_CLAIMS_DEBUG_DIR`)

`SynthesisService._debug_claims`, temporal y limitado a la corrección de
síntesis. **Desactivado por defecto**; nunca debe ponerse en `.env`.

- **Cuándo escribe:** solo si hay corrección; un registro por intento (1 y 2),
  enlazados por `run`.
- **Qué guarda:** `body` (cuerpo del intento), `answer_values` (posición, tipo
  y texto extraídos), `value_claims` (texto, fuente, referencia, derivación y
  los valores que el extractor encuentra en cada `text`), `defects` (los
  mismos de `[SYNTHESIS CORRECTION]`), `outcome` y, en el intento 1,
  `correction`: el JSON variable del mensaje de corrección. El texto fijo de
  la instrucción es el del código en esta versión.
- **Qué no guarda:** prompts, evidencia, filas, SQL, la pregunta, historial,
  credenciales ni cabeceras (`test_no_prompts_evidence_or_history`).
- **Neutralidad:** no cambia la validación ni el resultado; un fallo de
  escritura solo se anuncia (`[SYNTHESIS CLAIMS DEBUG] No se pudo escribir`).
- **Ubicación:** `synthesis_claims_debug.jsonl` dentro del directorio
  indicado, que debe quedar fuera del control de versiones.
- **Retirada:** es temporal. Se retira (o se decide conservar) cuando se
  cierre el diagnóstico de D20.

## 4. Resultados

- Prueba pedida: **la corrección declara los identificadores pero deja un
  número sin declarar** → se rechaza (`retry`, `rejected`) con la firma
  observada, en las variantes A y B (`UndeclaredNumberAfterCorrectionTests`).
- El diagnóstico distingue A ("5" sin declaración) de B ("4" sin declaración
  y "5" declarado).
- Suite nueva `verificar_diagnostico_declaraciones.py` (hoja de la cadena):
  12 de 12.
- Regresión: **912 de 912**, en la cadena y en todas las clases
  (`regresion.txt`).
- Diff aislado: `DIAGNOSTICO.diff` (servicio y suite).

## 5. Ejecución manual única (pendiente; requiere tu autorización)

Hace llamadas reales de pago (planner, estado de análisis, SQL y hasta dos
síntesis), además de Confluence y Monday para el catálogo. Una sola vez; si
falla, no se repite. No toca el uvicorn del puerto 8000 ni `.env`.

1. En una **ventana nueva de PowerShell**, desde `prototype/` (la variable
   solo existe en esa ventana):

   ```powershell
   $env:SYNTHESIS_CLAIMS_DEBUG_DIR = "C:\Users\User\AppData\Local\Temp\claude\C--Users-User-Desktop-UNIR-2DO-CICLO-Trabajo-de-fin-de-master-Benchmark-LLM-Models-llm-benchmark-prototype\533f4464-b039-46e2-b2b6-66c53f168064\scratchpad\d20_diag"
   ..\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
   ```

   Espera a `Application startup complete.`

2. En **otra ventana**, una sola petición, sin `conversation_id`
   (conversación nueva). El JSON usa escapes `\u` para evitar problemas de
   codificación en PowerShell 5.1:

   ```powershell
   $body = '{"question":"Mu\u00e9strame 5 facturas de Atlas que no est\u00e9n rechazadas, con su n\u00famero y su estado."}'
   Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8001/api/query -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 8
   ```

3. Detén la instancia del puerto 8001 con Ctrl+C y cierra esa ventana.
4. Entrega la respuesta JSON y las líneas del log de la instancia desde
   `[API] Solicitud recibida` hasta el final, como mínimo `[SQL DIAGNOSTICO]`,
   `[RESULT SIZE]` y `[SYNTHESIS CORRECTION]`.

**Cómo se lee:**

- **Sin corrección** (no se crea el archivo): `success` en el primer intento.
  D20 pasaría en esta ejecución; no es una garantía general.
- **Con corrección:** se contrastan, por intento, `body`, `answer_values` y
  `value_claims`. Se resuelve si el valor sin declarar es el mismo del
  intento 1 (A), uno nuevo (B) u otro caso.
- **Datos:** el archivo contiene los números reales de factura. Queda fuera
  del repositorio; aquí solo se registraría un resumen con los
  identificadores sustituidos, como en `../../POBLACION_CATALOGO/validacion_manual/`.

## Límites

- La causa del intento 2 **no está observada**; A y B son compatibles.
- Una sola ejecución real no es una garantía general: el cumplimiento depende
  del modelo.
- El diagnóstico no registra la pregunta ni la evidencia; para correlacionar
  con el log se usan `recorded_at` y el orden.

## 6. Resultado de la ejecución diagnóstica (2026-10-29)

Se ejecutó una vez, y el registro mostró un patrón **distinto** de las
hipótesis A y B: los estados se declararon como valores (cero valores
reconocidos) y se rechazaron aunque todos los valores estaban respaldados.
Análisis, causa confirmada y corrección: `../declaraciones_palabras/`.
A y B siguen siendo hipótesis sobre la ejecución anterior.
