# Validación mínima de P8 sobre `referencia_r15`: resultado de la ejecución única

Fecha: 2026-11-08. Autorizada sobre la congelación del commit `dc58ed2`. Sin cambios de código, criterios ni referencias durante la ejecución, y sin repeticiones.

**Resultado: P8 pasa los 15 criterios congelados.**

| Medida | Valor | Límite |
|---|---|---|
| Peticiones HTTP | 1 | 2 |
| Intentos a OpenAI | 8 | 25 |
| Reintentos del SDK | 0 | |
| Coste | 0,08778 USD | 2,00 USD |
| Tiempo | 28,0 s | |

Acumulado aproximado del proyecto: 16,49 USD. Las comprobaciones de `salida/comprobar_*.txt` (día UTC, «antes de hoy» y periodos) cumplen.

## Cómo terminó el flujo

| Pregunta | Respuesta |
|---|---|
| ¿Se activó D10? | **Sí.** El primer intento del intérprete creó `date_scope` (statement `Hoy`, cita `hoy`), y `resolve` lo rechazó |
| ¿Funcionó la corrección única? | **Sí.** La corrección quitó esa clave y conservó `status` (`Casos abiertos`, cita `están abiertos`). La revisión del estado la aceptó |
| ¿Hubo aclaración? | **No.** No se envió la respuesta prefijada |
| ¿Cómo terminó? | `status=success`, `evidence_sufficient=true`, sin errores: «Hoy hay **32** casos de Cobalto abiertos.» |

SQL ejecutado, sin filtro de fecha y sin periodo tipado:

```sql
SELECT COUNT(*) AS count
FROM support.cases
WHERE ("status" IN ('OPEN', 'IN_PROGRESS'));
```

El resultado coincide con la referencia independiente de 32.

## Qué acredita esta ejecución

Es una sola ejecución: una señal, no una tasa.

- **D10:** primera activación real de esa corrección, que dejó un contrato que el generador pudo representar.
- **Estado actual:** «hoy» se trató como estado, sin filtro de fecha.
- **E1:** el criterio corregido de P8 se cumplió estando fijado de antemano.

## Qué no acredita

- **D9** no se ejercitó en real: al desaparecer la clave no hubo condición repetida.
- **Salida de aclaración:** no se activó en real; está probada offline, con la síntesis real de r14.
- **Corrección de D3:** sigue sin activarse en una ejecución real.

## Estado de `referencia_r15`

| Caso | Evidencia |
|---|---|
| **P8** | Ejecución real de r15 |
| **P1 a P7** | Ejecución real de r13 más reproducción offline en r15. **No son ejecución real de r15** |
| **E3b, C5 y E6** | Ejecuciones reales anteriores; sus preguntas no contienen periodos |

## Evidencia

`salida/` contiene el resumen, las llamadas, el registro y los logs.
