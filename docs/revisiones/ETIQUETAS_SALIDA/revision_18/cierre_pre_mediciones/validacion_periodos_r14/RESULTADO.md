# Validación mínima de P8 sobre `referencia_r14`: resultado de la ejecución única

Fecha: 2026-11-08. Autorizada sobre la congelación del commit `fececff`. Sin cambios de código, criterios ni referencias durante la ejecución, y sin repeticiones.

**Resultado: no pasa.** P8 terminó sin SQL y sin recuento. No se publicó ningún dato incorrecto. `referencia_r14` no queda validada.

| Medida | Valor | Límite |
|---|---|---|
| Peticiones HTTP | 1 | 2 |
| Intentos a OpenAI | 6 | 25 |
| Reintentos del SDK | 0 | |
| Coste | 0,076398 USD | 2,00 USD |
| Tiempo | 31,7 s | |

Acumulado aproximado del proyecto: 16,40 USD. Las comprobaciones de `salida/comprobar_*.txt` cumplen.

**Criterios incumplidos:** `sql_forma_exacta`, `filtros_conservados`, `resultado_igual_referencia` y `respuesta_contiene_el_valor`. `sin_filtro_temporal` se cumple, y `resultado_igual_referencia` compara con 32.

## Qué ocurrió

1. La regla del backend leyó la pregunta como estado actual y no ofreció periodo tipado, como estaba previsto.
2. El intérprete creó, igual que en r13, una clave `date_scope` («Casos abiertos hoy.», cita `hoy`). La revisión del estado la aceptó.
3. Esa clave entró en `required_structured_bindings`, así que el generador debía representarla, sin ningún periodo disponible.
4. El generador declaró `answerable=false` porque «falta precisar el alcance de "hoy"».
5. La síntesis convirtió ese resultado en una pregunta dentro del cuerpo, con `status=success` y `evidence_sufficient=false`:

> ¿Te refieres a todos los casos de Cobalto que están abiertos actualmente, o solo a los creados hoy que siguen abiertos?

## Clasificación

**Defecto del prototipo (D10).** La referencia y el criterio de P8 eran correctos, y el resultado no depende de ellos.

| # | Defecto | Dónde | Efecto |
|---|---|---|---|
| D10 | Con lectura de estado, una clave cuya cita es solo el periodo queda como criterio obligatorio que nada puede representar | Contrato entre `AnalysisStateService` y la generación estructurada | El resultado depende del modelo: en r13 repitió la condición de estado, en r14 declaró la pregunta sin respuesta |

**D9 trató un síntoma.** Eliminar la condición repetida era correcto, pero la causa es la clave de D10, que apareció en las dos ejecuciones reales de P8.

**No es una aclaración del sistema.** No tiene identificador, ni `status=clarification_required`, ni ruta para recibir la respuesta fijada. La respuesta fijada no se envió, porque no había aclaración que responder. El texto es razonable para el usuario, pero contradice la lectura de estado del backend y no se puede continuar por el flujo de aclaración.

## Qué acredita esta ejecución

Una sola observación: una señal, no una tasa.

- «Hoy» no se convirtió en filtro de fecha ni en periodo tipado.
- Ante la falta de representación no se inventó ningún recuento.

## Qué no acredita

- `referencia_r14` no queda validada: P8 no llegó a generar SQL, así que tampoco se probó en real la eliminación de la condición repetida.
- P1 a P7 siguen siendo ejecución real de r13 más reproducción offline en r14.

## Evidencia

`salida/` contiene el resumen, las llamadas, el registro y los logs. El código no cambió durante la ejecución.
