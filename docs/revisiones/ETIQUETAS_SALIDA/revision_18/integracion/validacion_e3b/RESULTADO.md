# E3b con referencia_r7: resultado de la ejecución única

Fecha: 2026-11-06. Autorizada por el usuario: una ejecución, máximo 15 intentos y tope de 2,00 USD. Preparación: `PREPARACION.md`.

**Resultado: aprobado, 7/7 criterios, a la primera y sin repetir.**

| Criterio | Resultado |
|---|---|
| `sin_error` | sí |
| `estado_success` | sí |
| `sin_paso_fallido` | sí |
| `sin_llamadas_documentales` | sí |
| `resultado_igual_referencia` | sí: `CLOSED` 2, `IN_PROGRESS` 4, `OPEN` 4 |
| `respuesta_empareja_estado_total` | sí |
| `respuesta_http_publicada` | sí: HTTP 200 |

## Datos de la ejecución

| | |
|---|---|
| Código | `referencia_r7`, 78 ficheros sin diferencias, commit `691369d` |
| Tiempo de la petición | 28,5 s |
| Intentos a OpenAI | 8 de 15, sin reintentos ni intentos rechazados |
| Coste | 0,0839 USD de 2,00 USD |
| Herramienta y modo | `sql_query`, dominio `cobalto`, SQL completo (`[SQL GENERATION MODE] sql`) |
| Reparación | no (`sql_repaired: false`) |
| Estado de la base | 1 fila más en `conversation_turns` (de 406 a 407); las 4 filas de reglas, iguales |

**SQL ejecutado:**

```sql
SELECT c.status, COUNT(*) AS case_count
FROM support.cases AS c
WHERE c.priority = 'HIGH'
GROUP BY c.status;
```

**Respuesta publicada:**

> Casos de prioridad HIGH en Cobalto, por estado:
>
> - CLOSED: **2** casos.
> - IN_PROGRESS: **4** casos.
> - OPEN: **4** casos.

**Llamadas:** `gpt-5.4-mini` en `QueryPlan`, `AnalysisChange`, `AnalysisStateReview`, `AuthorizedOutputPlan`, `SQLCriteriaReview` y
`SQLOperationReview`; `gpt-6.1-sol` en `RelatedSQLGenerationResult` y `SynthesisGeneration`.

## Alcance y límites

- **Qué aporta:** el bloque del prompt del intérprete añadido en r4, que trata los atributos que agrupan registros, no alteró este caso
  agrupado. El resultado coincide con la consulta independiente de referencia.
- **Una ejecución es una señal, no una tasa.** No mide variabilidad.
- **No recorre** la documentación, la comprobación por regla ni M1. Tampoco se activaron r5 ni r6.
- **Coste:** es el del registrador, con sus tarifas de cota.

## Ejecución

- **Intérprete:** se usó `..\.venv\Scripts\python.exe` en lugar del `python` del comando preparado, porque las dependencias están en ese
  entorno. Los argumentos son los preparados.
- **Puerto 8001:** estaba libre, así que no hubo que detener ningún proceso. `servidor_capturas.log` no se tocó.
- **Evidencia:** `salida/` (`resumen.json`, `servidor.log`, `E3b/`, `registro/`) y `consola.txt`.
