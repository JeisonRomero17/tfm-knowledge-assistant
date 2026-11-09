# Coherencia del estado actual y validación mínima sobre `referencia_r15` (NO EJECUTADA, sin autorizar)

Fecha: 2026-11-08. Sustituye como preparación vigente a la de r14. Los resultados anteriores se conservan en `../validacion_periodos/`, `../validacion_periodos_r12/`, `../validacion_periodos_r13/` y `../validacion_periodos_r14/`.

## Qué cambia respecto a r14

**D10, coherencia entre lectura y criterios.** Con lectura de estado actual, `AnalysisStateService.resolve` rechaza antes de la revisión un criterio nuevo o cambiado que exprese el periodo, y usa la corrección única existente.

| Criterio (pregunta: `¿Cuántos casos de Cobalto están abiertos hoy?`) | Decisión | Motivo |
|---|---|---|
| Statement `Casos abiertos.`, cita `están abiertos` | Se conserva | Filtro de estado |
| Statement `Casos abiertos.`, cita `están abiertos hoy` | Se conserva | La statement no expresa el periodo |
| Statement `Casos abiertos hoy.`, cita `están abiertos hoy` | Se corrige | La statement lo expresa, con cualquier nombre de clave |
| Statement `Casos vigentes.`, cita `el día de hoy` | Se corrige | La cita no contiene otra cosa |
| `population` con el periodo en su statement | Se corrige | Mismo significado |
| Criterio heredado sin cambios (`se crearon hoy`) | No se revisa | No lo crea este turno |

Si la corrección vuelve a expresar el periodo, el paso falla sin SQL. Un periodo de creación pedido explícitamente no se toca: `¿Cuántos casos se crearon y están abiertos hoy?` es un hecho fechado, porque hay un evento fuera de la frase de estado.

**Salida de aclaración.** Una respuesta sin evidencia citada, sin operaciones resueltas y cuya primera frase es una pregunta ya no se publica como `success`: `ask()` la publica con `status=clarification_required`, identificador y `accepts_free_text`, y queda pendiente para poder responderla. Solo ocurre si no hubo pasos fallidos.

**Imposibilidad de respuesta.** No cambia: conserva el contrato existente. El paso queda `not_answerable`, sin evidencia, con `evidence_sufficient=false`, causa `unanswerable_part`, explicación del modelo y nota «Respuesta incompleta». Una explicación seguida de una oferta («No dispongo de ese dato. ¿Quieres…?») sigue siendo una explicación.

## Naturaleza de la evidencia

| Evidencia | Qué es | Qué cubre |
|---|---|---|
| **P1 a P7** | Ejecución real de r13, más reproducción offline en r15 | La ejecución real cubre llamadas, SQL, síntesis y respuesta con el código de r13. La reproducción recorre, con el código de r15, desde el plan grabado hasta la compilación |
| **P8** | Salidas reales de r13 y r14, reproducidas offline en r15 | Hoy no hay ninguna ejecución real de P8 con el código de r15 |
| **E3b, C5 y E6** | Ejecuciones reales anteriores | Sus preguntas no contienen periodos, así que las rutas de estado no actúan; y citan evidencia, así que la salida de aclaración tampoco |

**Ninguna de estas evidencias es una ejecución real de r15.**

**Reproducciones offline con salidas reales:**
- **r11, P2** y **r12, P7:** se detienen sin SQL o continúan si se recupera el periodo.
- **r13, P1 a P7:** mismas llamadas de estado, misma solicitud SQL, mismo SQL y mismos límites.
- **r13, P8 (estado duplicado) y r14, P8 (`answerable=false`):** ambas activan la corrección única. Si la corrección quita la clave, se genera `status IN ('OPEN', 'IN_PROGRESS')` sin periodo; si vuelve a crearla, se detiene sin SQL. La corrección usada en la prueba es un fixture construido a partir de la salida real, porque ninguna ejecución real ha llegado a ella.
- **r14, síntesis real:** su pregunta se detecta y se publica como aclaración que se puede responder.

Los resultados finales están en `RESULTADO_OFFLINE.md`.

## Validación de pago mínima (solo tras autorización expresa)

**Solo P8.** El criterio es el de r14: referencia 32 (`referencia_p8.txt`), conjunto exacto de estados y sin filtro de fecha.

| | |
|---|---|
| Peticiones HTTP | **Máximo 2**: la pregunta y, si hay aclaración pertinente, su respuesta |
| Intentos a OpenAI | **Máximo 25**, contando los reintentos del SDK |
| Tope | **2,00 USD**: el registrador reserva hasta unos 1,54 USD por intento de Sol antes de enviarlo |
| Esperado | **0,08 USD** por la vía directa; **hasta unos 0,15 USD** con aclaración |

Respuesta fijada a una aclaración pertinente: `Contar los casos de Cobalto que están abiertos actualmente`.

Desde `prototype/`, con PostgreSQL activo y el puerto 8001 libre:

```powershell
..\.venv\Scripts\python.exe -X utf8 docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/ejecucion/lanzar.py .env docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos_r15/validacion_periodos_r15.py ejecutar --autorizado docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos_r15/salida
```

## Pendientes reales

| Pendiente | Situación |
|---|---|
| Correcciones de D3 y D10 en real | Probadas offline. D10 puede activarse en P8: el intérprete creó esa clave en las dos ejecuciones reales. D3 depende de que el intérprete omita la clave |
| Consultas con agrupación o JOIN y periodo | Van por SQL completo, sin periodo tipado: el filtro depende de la revisión del LLM. Límite de diseño |
| Léxico cerrado de periodos | Otra expresión («anteayer») no activa la guarda |
| Detección de la pregunta sustitutiva | Regla léxica sobre la primera frase. Una pregunta al final de una explicación no se detecta, por diseño |
| Columna temporal elegida | `created_at` frente a `closed_at` depende del generador y de la revisión |
| Recuentos de 0 en P1 a P4 | No distinguen un día de diferencia; la frontera la comprueba `zona/comprobar_periodos.py` |
| Resto del plan | M2, instalación aislada, estado final, fusión y etiqueta, y batería del TFM |
