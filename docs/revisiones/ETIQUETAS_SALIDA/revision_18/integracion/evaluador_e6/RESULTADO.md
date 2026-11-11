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
| `prueba_evaluador_e6_offline.py` (sin red, LLM ni base) | 28 pruebas, 0 fallos en el port (`f48a8fb`); **44 pruebas, 0 fallos** tras la corrección de E3b y de la asociación de E6 |
| `mutantes_evaluador_e6.py` | 18 de 18 en el port; **31 de 31 detectados** tras la corrección: 14 del evaluador de E6, 9 de `evaluador_por_nombre.py` y 8 del cableado (`mutantes_evaluador_e6_resultado.txt`) |
| Contraste en solo lectura con las herramientas de la base (`reevaluar_sql_guardados.py`), en la **base aislada** de la instalación desde cero | Los dos brazos: matriz 30/30, complementos 7/7, contraejemplos E2 15/15 y referencia exacta (Luis Mendoza 4, Diego Salazar 3, José Castro 3) |
| Lectura posicional de la base sobre los mismos SQL | Control: igual a la referencia. **m2: Luis Mendoza 2, Diego Salazar 4, José Castro 6**, es decir, los identificadores de agente leídos como recuentos |
| Regresión encadenada `verificar_periodos_robustez.py` y `run_all_verificar` | 1559 pruebas, 37 omitidas, 0 fallos en las dos |
| Arneses offline: r8, periodos, r15 y r9 | 46, 32, 16 y 9 pruebas, 0 fallos |
| Backend frente a `9f92a69` | `git diff 9f92a69 -- backend` vacío; los 79 ficheros coinciden con `referencia_r15/indice.json` |

El contraste se hizo en la base aislada (`tfm_aislada`, puerto 5434), que tiene los mismos datos validados; el script se niega a ejecutarse con otra base. El contenedor se paró al terminar. Es una comprobación de instalación local, no una validación de extremo a extremo.

## Las dos lecturas posicionales restantes, corregidas (2026-11-11)

El port dejaba dos lecturas posicionales. Se corrigen offline en `evaluador_por_nombre.py`, cableado en `cableado.py`. Las preguntas, las referencias y las herramientas históricas no cambian.

| Criterio | Antes | Ahora |
|---|---|---|
| E6, `respuesta_contiene_cada_fila` | La respuesta debía contener algún texto y algún entero de cada fila. Un identificador podía bastar: falso aprobado | Cada agente debe ir con su recuento en la misma cláusula de la respuesta. El recuento se lee por nombre de columna, nunca de un identificador. El emparejamiento es el de E3b (`validar_e3b_r7.state_total_pairs_match`) |
| E3b, `resultado_igual_referencia` | Primer texto y primer entero de cada fila: un identificador entero antes del recuento daba un falso fallo, o un falso aprobado si coincidía | Estado y recuento por nombre de columna (`estado`/`status`; el recuento con las mismas palabras que E6). Si faltan o son ambiguos, el criterio falla con un error explícito |

E3b añade también el criterio `columnas_identificadas_por_nombre`, como E6.

**Regresiones** (`prueba_evaluador_e6_offline.py`):
- **E3b:**
  - acepta el resultado correcto en las 6 permutaciones de columnas, con un identificador incluido;
  - rechaza un recuento incorrecto aunque otro entero de la fila (`status_id`) coincida con la referencia. La lectura posicional de la base lo aceptaba, y la prueba lo demuestra;
  - lee por nombre las filas reales de r8 (`status`, `total_casos`).
- **E6:**
  - acepta la respuesta real de los dos brazos y las tres de r9 en las 6 permutaciones de columnas;
  - rechaza la respuesta que asocia el identificador del agente como recuento, en lista, en frase y en tabla;
  - rechaza los recuentos intercambiados u omitidos y las respuestas que no emparejan cada agente con su recuento.

Las 11 respuestas reales de E6 con éxito que hay en el repositorio emparejan cada agente con su recuento.

**Límite conocido:** el emparejamiento de E3b separa las cláusulas por comas, así que «Diego Salazar, 3» no se acepta. Es conservador: puede dar un falso fallo, no un falso aprobado. Ninguna respuesta real registrada usa esa forma.
