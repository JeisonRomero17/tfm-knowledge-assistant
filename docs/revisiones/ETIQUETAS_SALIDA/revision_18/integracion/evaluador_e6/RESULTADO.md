# Evaluador de E6 por nombre de columna, portado a la base `9f92a69`

Fecha: 2026-11-09. Sin llamadas de pago, sin cambios en el entorno activo, sin fusión ni etiqueta.

## Qué se porta y qué no

| Se porta desde `mejora/m2-b` | No se porta |
|---|---|
| `evaluador_e6.py`, copiado sin cambios desde `comparacion_m2/evaluador_e6.py` | El revisor M2 y sus prompts. **La base conserva el revisor por regla original** |
| Las pruebas del evaluador y sus mutantes, adaptados a la base | El servidor del brazo, la congelación y el veredicto de la fase 2, que solo tienen sentido en M2 |
| Los SQL guardados de los dos brazos del par 1 como datos de prueba (`sql_guardados_e6.json`) | Ningún cambio en `backend/`, `frontend/`, `scripts/` ni en los `verificar_*.py` |

`cableado.py` aplica el evaluador sobre el arnés de la base (`cierre_pre_mediciones/revalidacion_r8/revalidacion_r8.py`) sin editar sus ficheros:
- sustituye `by_label`, que tomaba el primer entero como recuento, por la lectura por nombre;
- añade el criterio `columnas_identificadas_por_nombre` a E6;
- añade `evaluador_e6.py` y `cableado.py` a los ficheros congelados, así que una congelación anterior deja de valer;
- expone `EVALUATION_DEPENDENCIES`, que envuelve `evaluate_e3a` para que las herramientas de contraste solo reciban la proyección `etiqueta, recuento`.

Las herramientas de contraste históricas no se modifican: son la evidencia de las ejecuciones pasadas.

## Datos de prueba

`sql_guardados_e6.json` conserva el resultado del paso SQL de cada brazo: SQL generado, columnas y filas. Cada uno guarda su origen (ruta en `mejora/m2-b`, blob de git y SHA-256 del fichero). Una prueba los compara con el blob cuando la rama está disponible.

| Brazo | Columnas |
|---|---|
| control | `nombre_agente`, `casos_sla_incumplido` |
| m2 | `assigned_agent_id`, `agente_asignado`, `casos_sla_incumplido` |

## Resultados

| Comprobación | Resultado |
|---|---|
| `prueba_evaluador_e6_offline.py` (sin red, LLM ni base) | **28 pruebas, 0 fallos** |
| `mutantes_evaluador_e6.py` | **18 de 18 detectados**: 14 del evaluador y 4 del cableado (`mutantes_evaluador_e6_resultado.txt`) |
| Contraste en solo lectura con las herramientas de la base (`reevaluar_sql_guardados.py`), en la **base aislada** de la instalación desde cero | Los dos brazos: matriz 30/30, complementos 7/7, contraejemplos E2 15/15 y referencia exacta (Luis Mendoza 4, Diego Salazar 3, José Castro 3) |
| Lectura posicional de la base sobre los mismos SQL | Control: igual a la referencia. **m2: Luis Mendoza 2, Diego Salazar 4, José Castro 6**, es decir, los identificadores de agente leídos como recuentos |
| Regresión encadenada `verificar_periodos_robustez.py` y `run_all_verificar` | 1559 pruebas, 37 omitidas, 0 fallos en las dos |
| Arneses offline: r8, periodos, r15 y r9 | 46, 32, 16 y 9 pruebas, 0 fallos |
| Backend frente a `9f92a69` | `git diff 9f92a69 -- backend` vacío; los 79 ficheros coinciden con `referencia_r15/indice.json` |

El contraste se hizo en la base aislada (`tfm_aislada`, puerto 5434), que tiene los mismos datos validados; el script se niega a ejecutarse con otra base. El contenedor se paró al terminar. Es una comprobación de instalación local, no una validación de extremo a extremo.

## Limitaciones del evaluador que siguen abiertas

La corrección solo cubre la lectura del recuento por nombre de columna. Hay dos lecturas posicionales parecidas que no se tocaron:

1. **E6, `respuesta_contiene_cada_fila`** (`e3/comprobar_e3.py:383`) exige que la respuesta contenga *algún* texto y *algún* entero de cada fila. Con una columna de identificador, el identificador podría satisfacerlo sin que el recuento aparezca. Puede dar un falso aprobado, no un falso fallo.
2. **E3b, `resultado_igual_referencia`** (`e3/comprobar_e3.py:391`) toma el primer texto y el primer entero de cada fila. Un identificador entero antes del recuento daría un falso fallo, como en E6.

En el brazo m2, la respuesta publicada sí contiene los tres recuentos, así que el punto 1 no alteró su veredicto. No se revisaron con este fin las demás ejecuciones registradas. Corregirlas queda fuera de este port y se propone en la batería (`../../cierre_pre_mediciones/bateria_mediciones/BATERIA.md`).
