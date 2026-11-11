# Batería de mediciones del TFM sobre el entorno activo

Fechas: preparada el 2026-11-09 y congelada el 2026-11-11 a las 17:45 UTC. **Congelada, no ejecutada.** Sin llamadas de pago, sin fusión ni etiqueta.

| Fichero | Qué es |
|---|---|
| `ejecutar_bateria.py` | Ejecutor: `especificar`, `congelar` y `ejecutar --autorizado` |
| `congelado/indice.json` | Congelación en solo lectura: commit, backend, arnés, plan, reglas y referencias |
| `bateria.json` | Plan legible y estimaciones, generados por el ejecutor |
| `prueba_bateria_offline.py`, `mutantes_bateria.py` | Pruebas offline y mutantes del ejecutor |

## 1. Commit congelado y entorno

| | Valor |
|---|---|
| **Commit congelado** | **`f10781d`** (rama `alcance/temporal`) |
| Backend | Idéntico a `9f92a69` (`referencia_r15`): huella `a219838a…`, los 79 ficheros iguales |
| Revisor documental | El original, por regla. M2 no está |
| Evaluadores | E6 y E3b por nombre de columna (`integracion/evaluador_e6/`) |
| Arnés congelado | 20 ficheros por SHA-256: ejecutor, evaluadores, cableado, arneses r8, de periodos y r15, comprobaciones de zona, `comprobar_e3/e4`, herramientas de contraste, servidor registrado, registrador y `codigo.py` |
| **Entorno de la medición** | **El activo:** base `tfm_postgres` en 5433, índice de Confluence, reglas en caché y Monday reales. El backend arranca desde este repositorio en `127.0.0.1:8001`, uno por ronda, con el perfil `validated` |
| Lo que no se toca | El uvicorn del usuario en 8000, el frontend y `.env`, que el lanzador carga sin mostrarlo |
| Escrituras | Solo las del propio backend: el historial de conversaciones en `assistant_config.conversation_turns`, como en las validaciones anteriores |

Al ejecutar, antes de arrancar nada y de gastar, el ejecutor comprueba que todo coincide con lo congelado:
- el backend, el arnés y el plan;
- las referencias, que vuelve a leer;
- los modelos, las reglas y las fuentes (Monday con coincidencias, página RAG general indexada);
- que el puerto 8001 está libre;
- las tres comprobaciones de zona.

Si algo no coincide, se detiene sin gastar.

## 2. Casos, preguntas y resultados esperados (congelados)

Las preguntas y los resultados esperados no cambian respecto de la preparación. Los resultados esperados son las referencias leídas de la base activa y de Monday al congelar. Todas coinciden con las registradas en r8, r13, r15 y E4.

| Caso | Bloque | Pregunta | Resultado esperado | Criterios |
|---|---|---|---|---|
| E3b | A | ¿Cuántos casos de prioridad HIGH hay en Cobalto por estado? | CLOSED 2, IN_PROGRESS 4, OPEN 4 | 12 |
| C5a | A | Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado. | 5 filas de las 18 no REJECTED | 16 |
| C5b | A | ¿Y cuántas son en total? (seguimiento de C5a) | 18 | 15 directa; 8 + 16 con aclaración |
| P1 | A | ¿Cuántos casos de Cobalto se crearon hoy? | 0 | 20 |
| P2 | A | ¿Cuántas facturas de Atlas se crearon ayer? | 0 | 20 |
| P3 | A | ¿Cuántos casos de Cobalto se crearon esta semana? | 0 | 20 |
| P3b | A | ¿Y de prioridad HIGH? (seguimiento de P3) | 0 | 22; aclaración 6 |
| P4 | A | ¿Cuántas facturas de Atlas se crearon en los últimos siete días? | 0 | 20 |
| P5 | A | ¿Cuántos casos de Cobalto se crearon antes de hoy? | 40 | 20 |
| P6 | A | ¿Y de prioridad HIGH? (seguimiento de P5) | 10 | 22; aclaración 6 |
| P7 | A | Muéstrame 3 facturas de Atlas creadas antes de hoy, con su número y su estado. | 3 de las 30 filas, `LIMIT 3` | 20 |
| P8 | A | ¿Cuántos casos de Cobalto están abiertos hoy? | 32 (OPEN + IN_PROGRESS), sin filtro de fecha | 15; aclaración 5 |
| E6 | A | Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por agente? | Luis Mendoza 4, Diego Salazar 3, José Castro 3 | 23 |
| C1 | B | ¿Cuántas facturas de Atlas están en estado rechazado? | 12 | 14 |
| C2 | B | ¿Cuántos intentos de movimiento hay en Boreal? | 101 | 14 |
| C3 | B | ¿Qué tareas del proyecto Boreal tienen prioridad Alta? | Ítems 13197483532, 13197484812 y 13197485158 del tablero 18433805133 | 14 |
| C4 | B | Según el procedimiento general de soporte, ¿en qué categorías se clasifica inicialmente una incidencia? | Funcional, Técnica, Acceso y Datos (página 589825 v2) | 15 |

Las listas exactas de criterios están en `bateria.json`, bajo `plan.casos[].criterios`. Una prueba offline exige que cada turno produzca exactamente esos criterios, ni más ni menos.

**Respuestas fijadas, si el sistema pide aclarar:**
- C5b: «Contar solo las facturas de Atlas que no estén rechazadas»;
- P3b: «Contar los casos creados esta semana con prioridad HIGH»;
- P6: «Contar los casos creados antes de hoy con prioridad HIGH»;
- P8: «Contar los casos de Cobalto que están abiertos actualmente».

**Cambios de criterio respecto de las validaciones anteriores.** Solo se tocan los dos que leían por posición:
- en E6, `respuesta_contiene_cada_fila` exige ahora que cada agente vaya con su recuento;
- en E3b, `resultado_igual_referencia` lee el recuento por nombre.

E6 y E3b añaden además `columnas_identificadas_por_nombre`. Los demás criterios son los de los arneses congelados.

## 3. Repeticiones, orden y límites definitivos

| | Valor |
|---|---|
| Repeticiones | **3 por caso**, en 3 rondas. Cada ronda ejecuta los 17 casos una vez, en el orden de la tabla, con un servidor nuevo |
| Peticiones esperadas | 19 por ronda sin aclaraciones; hasta 23 con todas las aclaraciones posibles |
| **Coste estimado** | **3,42 USD**: 1,02 del bloque A y 0,12 del B por ronda, con el máximo registrado de cada caso |
| Límite global | **5,50 USD, 75 peticiones HTTP y 600 intentos a OpenAI** |
| Límite por ronda | **3,00 USD y 200 intentos.** No se empieza una ronda con menos de 1,60 USD disponibles |
| Reserva por intento | El registrador rechaza un intento si su peor caso supera lo que queda (unos 1,54 USD para Sol) |
| Margen horario | No se empieza una ronda a menos de 60 minutos de las 00:00 UTC |
| Duración estimada | Unos 7-10 minutos por ronda |

## 4. Cómo se registra cada resultado

Cada par (ronda, caso) tiene **un único** resultado en `resumen.json` (`registros`), con la ruta seguida, los criterios fallidos o ausentes, el tiempo, el coste, las llamadas y los turnos completos:

| Resultado | Cuándo | ¿Éxito? |
|---|---|---|
| `pasa_directa` | El turno cumple exactamente todos sus criterios | Sí |
| `pasa_tras_aclaracion` | La aclaración cumple sus criterios **y** el turno con la respuesta fijada cumple los suyos | Sí, contado aparte |
| `no_pasa` | Se ejecutó y falla algún criterio, o falta alguno | No |
| `no_pasa_aclaracion` | Pidió aclarar y la aclaración no cumple sus criterios (no se envía la respuesta fijada), o pidió aclarar en un caso que no la tiene prevista | No |
| `error_arnes` | El evaluador falló; se guarda la traza y la evidencia, y la ronda sigue | No |
| `no_ejecutado_dependencia` | Seguimiento (C5b, P3b o P6) cuyo caso previo no pasó en esa ronda | No |
| `no_ejecutado_parada` | La batería se detuvo antes | No |

En `recuento` se reporta, por caso:
- éxitos sobre las 3 planificadas (`k/3`), nunca sobre las ejecutadas;
- el desglose de los 7 resultados;
- las aclaraciones pedidas;
- los tiempos de los casos ejecutados (con la mediana) y el coste.

Un caso fallido no detiene la batería.

**Paradas (el resto se registra como `no_ejecutado_parada`):**
- cualquier verificación previa;
- el backend no queda listo o deja de responder;
- un límite de peticiones o de presupuesto, incluido el del registrador;
- cerca del cambio de día UTC: no se empieza una ronda a menos de 60 minutos;
- el día UTC cambia durante una ronda: esa ronda queda marcada y no se empiezan más.

No hay reintentos: las repeticiones son las tres rondas fijadas.

## 5. Qué se probó offline

| Comprobación | Resultado |
|---|---|
| Reproducción de una salida real grabada de cada caso por el ejecutor (r8, r9, r13, r15 y E4), en las 3 rondas | **17 de 17 casos 3/3**; P3b y P6 por aclaración; cada turno con exactamente sus criterios |
| Fallo de C5a en la ronda 2 | C5a 2/3 `no_pasa`, C5b `no_ejecutado_dependencia` en R2 y 2/3; la batería sigue |
| Aclaración fallida, error del evaluador de E6, límite de peticiones, límite del registrador, servidor que no arranca, cambio de día y cerca de medianoche | Cada uno con su resultado; ninguno cuenta como éxito |
| Paradas previas: referencias, plan, backend, arnés, modelos, Monday, puerto, reglas y zona | Se detiene antes de arrancar el servidor |
| `prueba_bateria_offline.py` | 28 pruebas, 0 fallos |
| `mutantes_bateria.py` | **22 de 22 detectados** |
| Evaluadores (`integracion/evaluador_e6/`) | 44 pruebas; 31 de 31 mutantes |
| Regresión y arneses anteriores | 1559/0; r8 46, periodos 32, r15 16, r9 9 |

La reproducción de C1–C4 usa la ejecución en proceso de E4: el cuerpo HTTP se sintetiza a partir de la respuesta interna. Las herramientas de contraste de E6 se sustituyen por informes fijos. Es una prueba del ejecutor, no una evidencia nueva del sistema.

## 6. Dos tipos de resultado, separados

| | Instalación local (entorno aislado) | Validación de extremo a extremo (entorno activo) |
|---|---|---|
| Qué prueba | Que la base se instala y arranca desde cero, y que el contraste de E6 da lo mismo con los datos sembrados | Que el sistema responde bien por `POST /api/query`, con LLM, Confluence, reglas y Monday reales |
| Resultado | Hecho, sin llamadas: `instalacion_aislada/RESULTADO.md` y `integracion/evaluador_e6/reevaluacion/` | **Pendiente: esta batería** |

La evidencia real anterior (r8, r9, r13, r15 y E4) se obtuvo sobre versiones de código anteriores. P1–P7 tienen ejecución real en r13 y reproducción offline en r15. La batería será su primera ejecución real sobre el código medido.

## 7. Límites conocidos

- **P1–P4 esperan 0,** porque los datos son de septiembre de 2026. Los límites del periodo los acreditan `sql_forma_exacta` y `limites_aplicados_correctos`.
- **El emparejamiento agente↔recuento es conservador:** «Diego Salazar, 3» no se acepta. Puede dar un falso fallo, nunca un falso aprobado.
- **Con 3 rondas, los resultados son señales (`k/3`), no tasas.**

## 8. Para ejecutar (requiere autorización expresa)

```
python -X utf8 docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/ejecucion/lanzar.py .env docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/bateria_mediciones/ejecutar_bateria.py ejecutar --autorizado docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/bateria_mediciones/salida
```
