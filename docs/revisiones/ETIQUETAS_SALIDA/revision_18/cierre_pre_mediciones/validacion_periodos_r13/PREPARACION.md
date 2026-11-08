# Validación real de los periodos sobre `referencia_r13`: preparación congelada (NO EJECUTADA, sin autorizar)

Fecha: 2026-11-08. Los resultados fallidos de r11 y r12 se conservan en `../validacion_periodos/` y `../validacion_periodos_r12/`.

## Qué cambia respecto a r12

**D3:** un hecho fechado sin key propia para su periodo se rechaza ahora dentro de `AnalysisStateService.resolve`, antes de la revisión. Así usa la corrección única que ya existía y no añade intentos.

| Situación | Comportamiento |
|---|---|
| Plan inicialmente válido, o pregunta sin periodo | Sin ninguna llamada nueva |
| Periodo sin key propia, la corrección lo recupera | La consulta continúa |
| Periodo sin key propia, la corrección vuelve a omitirlo | El paso falla sin SQL y sin publicar ningún dato; no se paga la revisión de ese candidato |
| `están abiertos hoy` | Estado actual, sin corrección |
| `casos de hoy`, sin criterio del periodo | Se pide aclaración, sin gastar la corrección |

La guarda final del orquestador se conserva como última barrera y sigue atendiendo la aclaración de la lectura ambigua. La orientación de la corrección tampoco empuja ya una lectura ambigua hacia un periodo.

## Casos, criterios y límites

**Los mismos nueve casos, criterios y límites** que `../validacion_periodos/PREPARACION.md`: P1, P2, P3, P3b, P4, P5, P6, P7 y P8.

| | |
|---|---|
| Peticiones | **Máximo 11** |
| Intentos a OpenAI | **Máximo 110**, contando los reintentos del SDK |
| Tope efectivo | **2,50 USD** |
| Esperado | **0,50-0,75 USD** |

**Se repiten los nueve** porque el cambio afecta al recorrido de todos los casos con periodo. **E3b, C5 y E6 no se repiten:** sus preguntas no contienen periodos, así que la comprobación nueva no actúa sobre ellas.

## Comando (solo tras autorización expresa)

Desde `prototype/`, con PostgreSQL activo y el puerto 8001 libre:

```powershell
..\.venv\Scripts\python.exe -X utf8 docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/ejecucion/lanzar.py .env docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos_r13/validacion_periodos_r13.py ejecutar --autorizado docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos_r13/salida
```
