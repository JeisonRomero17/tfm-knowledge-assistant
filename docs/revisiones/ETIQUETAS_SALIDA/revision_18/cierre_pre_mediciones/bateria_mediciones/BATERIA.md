# Batería de mediciones del TFM sobre el entorno activo: preparación

Fecha: 2026-11-09. **Preparada, no ejecutada.** Sin llamadas de pago, sin cambios en el entorno activo, sin fusión ni etiqueta.

La especificación ejecutable es `bateria.json`, generada por `especificacion.py` a partir de los arneses congelados. Las preguntas, las respuestas fijadas, los SQL de referencia y los criterios no se copian a mano.

## 1. Commit candidato

**`f48a8fb`** (rama `alcance/temporal`): la base `9f92a69` (`referencia_r15`) más el evaluador de E6 por nombre de columna (`integracion/evaluador_e6/RESULTADO.md`).

| Comprobación | Resultado |
|---|---|
| `git diff 9f92a69 f48a8fb -- backend frontend scripts` | Vacío |
| Huella del backend frente a `referencia_r15/indice.json` | Los 79 ficheros coinciden |
| Revisor documental | El original, por regla. M2 no está |
| Regresión offline | 1559 pruebas, 37 omitidas, 0 fallos |

Los cambios desde `9f92a69` son solo de documentación y arneses. El commit que añade esta batería tampoco toca el backend.

## 2. Dos tipos de resultado, separados

| | Instalación local (entorno aislado) | Validación de extremo a extremo (entorno activo) |
|---|---|---|
| Qué prueba | Que la base se instala y arranca desde cero, y que el contraste de E6 da lo mismo con los datos sembrados | Que el sistema responde bien por `POST /api/query`, con LLM, Confluence, reglas y Monday reales |
| Dónde | `C:\Users\User\tfm_aislada`, base `tfm_aislada` en 5434 | Base activa en 5433, backend en 8001 |
| Llamadas de pago | Ninguna | Sí: requiere autorización |
| Resultado actual | Hecho: `instalacion_aislada/RESULTADO.md` y el contraste de `evaluador_e6/reevaluacion/` | **Pendiente: esta batería** |
| Qué no puede probar | Ninguna consulta de extremo a extremo: no hay fuentes externas ni LLM | La instalación desde cero |

Las ejecuciones reales anteriores se hicieron sobre versiones de código anteriores (r8, r9, r13, r15 y E4). Se citan como evidencia previa, no como mediciones de `f48a8fb`.

## 3. Casos

Bloque A: los casos que han sostenido la validación de r18. Bloque B (recomendado): las fuentes que el bloque A no cubre solas, es decir, Monday, RAG general y SQL de Boreal.

| Caso | Pregunta | Resultado esperado | Criterios | Última evidencia real |
|---|---|---|---|---|
| E3b | ¿Cuántos casos de prioridad HIGH hay en Cobalto por estado? | CLOSED 2, IN_PROGRESS 4, OPEN 4 | 11 | r8: pasa |
| C5a | Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado. | 5 de las 18 facturas no REJECTED | 6 | r8: pasa |
| C5b | ¿Y cuántas son en total? (seguimiento de C5a) | 18 | 7, o 8 + 8 si aclara | r8: pasa |
| P1 | ¿Cuántos casos de Cobalto se crearon hoy? | 0 | 20 | r13 más reproducción offline en r15 |
| P2 | ¿Cuántas facturas de Atlas se crearon ayer? | 0 | 20 | ídem |
| P3 | ¿Cuántos casos de Cobalto se crearon esta semana? | 0 | 20 | ídem |
| P3b | ¿Y de prioridad HIGH? (seguimiento de P3) | 0 | 22 | ídem |
| P4 | ¿Cuántas facturas de Atlas se crearon en los últimos siete días? | 0 | 20 | ídem |
| P5 | ¿Cuántos casos de Cobalto se crearon antes de hoy? | 40 | 20 | ídem |
| P6 | ¿Y de prioridad HIGH? (seguimiento de P5) | 10 | 22 | ídem |
| P7 | Muéstrame 3 facturas de Atlas creadas antes de hoy, con su número y su estado. | 3 filas válidas, `LIMIT 3` | 20 | ídem |
| P8 | ¿Cuántos casos de Cobalto están abiertos hoy? | 32 (OPEN + IN_PROGRESS), sin filtro de fecha | 15 | r15: pasa |
| E6 | Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por agente? | Luis Mendoza 4, Diego Salazar 3, José Castro 3 | 23 | r9: pasa 3/3 |
| C1 (B) | ¿Cuántas facturas de Atlas están en estado rechazado? | 12 | 6 | E4: pasa |
| C2 (B) | ¿Cuántos intentos de movimiento hay en Boreal? | 101 | 6 | E4: pasa |
| C3 (B) | ¿Qué tareas del proyecto Boreal tienen prioridad Alta? | 3 tareas de Monday | 6 | E4: pasa |
| C4 (B) | Según el procedimiento general de soporte, ¿en qué categorías se clasifica inicialmente una incidencia? | Funcional, Técnica, Acceso y Datos (página 589825 v2) | 6 | E4: pasa |

**Respuestas fijadas si el sistema pide aclarar.** C5b: «Contar solo las facturas de Atlas que no estén rechazadas». P3b y P6: las del arnés de periodos. P8: «Contar los casos de Cobalto que están abiertos actualmente». Una aclaración pertinente no es un fallo: se evalúa el turno que sigue.

**Criterios.** Son los de los arneses congelados, sin cambios. Hay una excepción: E6 añade `columnas_identificadas_por_nombre` y lee el recuento por nombre. La lista exacta de cada caso está en `bateria.json`. Un caso pasa solo si cumple todos sus criterios.

**Por qué incluir P1–P7.** Si la versión final va a reportar el comportamiento de los periodos, hace falta una ejecución real sobre el código medido. Hoy su evidencia es la ejecución real de r13 más la reproducción offline en r15. Sin esta batería, el informe tendría que decirlo así.

**T1 y T2 no se incluyen.** T1 es la misma pregunta que P5. T2 («¿Cuántas facturas de Atlas se crearon antes de hoy?», 30) solo añadiría «antes de hoy» en Atlas, que P7 ya ejercita. Añadirlo costaría unos 0,056 USD por ronda.

## 4. Repeticiones y orden

- **Tres repeticiones por caso**, por rondas. La ronda *k* ejecuta cada caso una vez, en el orden de la tabla. Así las repeticiones se reparten en el tiempo en lugar de agruparse.
- Los seguimientos van en la misma conversación que su caso previo, dentro de la misma ronda.
- Cada ejecución se hace una sola vez. Las repeticiones son las fijadas aquí, no reintentos.
- Con tres observaciones por caso, los resultados se reportan como *k*/3: son señales, no tasas. Cinco repeticiones costarían 1,7 veces más (unos 5,7 USD con A y B).

## 5. Presupuesto y límites

| Concepto | Valor |
|---|---|
| Coste estimado por ronda (máximo registrado de cada caso) | A: 1,02 USD · B: 0,12 USD |
| **Coste estimado total con 3 rondas** | **Solo A: 3,05 USD · A y B: 3,42 USD** |
| Límite global | 5,50 USD |
| Límite por ronda | 2,80 USD: el coste de la ronda más la reserva de un intento de Sol (1,54 USD) |
| No se empieza una ronda con menos de | 1,60 USD disponibles |
| Peticiones HTTP | ≤ 75 (unas 21 por ronda con aclaraciones) |
| Intentos a OpenAI | ≤ 200 por ronda y ≤ 600 en total. Se esperan unos 125 por ronda |
| Duración estimada | Unos 7 minutos por ronda; unos 25 minutos en total |

Gasto real acumulado del proyecto antes de la batería: unos 16,5 USD, más lo gastado en la fase 2 de M2.

## 6. Paradas

**Detienen la batería:**
- una verificación previa fallida: código distinto del congelado, perfil de modelos que no sea `validated`, reglas de la página 524330 v6 distintas de las esperadas, páginas o versiones de Confluence distintas, o datos (huellas md5) y referencias distintos de los congelados;
- el backend de 8001 no responde;
- se alcanza un límite de presupuesto, de peticiones o de intentos;
- cambia el día UTC durante una ronda con periodos. No se empieza una ronda a menos de 60 minutos de las 00:00 UTC.

**No detienen la batería:**
- un caso que no pasa: se conserva su evidencia y la ronda sigue. Esto es distinto de las validaciones anteriores, que se paraban en el primer fallo;
- un seguimiento cuyo caso previo no pasó (C5b, P3b, P6) no se ejecuta en esa ronda y se registra como «no ejecutado por dependencia».

## 7. Qué se reporta por caso

- Casos que pasan, de 3, y qué criterios fallaron.
- Latencia (mediana, mínima y máxima), coste e intentos.
- Reparaciones de SQL, correcciones de síntesis y aclaraciones.
- Activaciones de las correcciones únicas que siguen sin activarse en real, como D3.
- `evidence_sufficient`, y `context_reliable` en los seguimientos.

## 8. Límites conocidos de lo que medirá

- **P1–P4 esperan 0:** los datos son de septiembre de 2026. El valor por sí solo no demuestra los límites del periodo; los demuestran los criterios `sql_forma_exacta` y `limites_aplicados_correctos`, que comprueban el SQL y los límites aplicados.
- **Dos lecturas posicionales siguen en los evaluadores** (`integracion/evaluador_e6/RESULTADO.md`). En E6, `respuesta_contiene_cada_fila` acepta cualquier entero de la fila, así que podría dar un falso aprobado. En E3b, `resultado_igual_referencia` toma el primer entero de cada fila, así que podría dar un falso fallo. Se propone corregirlas por nombre, offline y con mutantes, antes de congelar. Necesita tu decisión, porque cambia criterios congelados.
- **El bloque B** mide RAG general, Monday y Boreal sobre el código candidato. Su última evidencia real es E4, del 2026-11-03, sobre código anterior.

## 9. Qué falta antes de ejecutar

1. Decidir: bloque B sí o no; 3 o 5 repeticiones; corregir o no las dos lecturas posicionales.
2. Escribir el ejecutor de la batería sobre `cableado.cargar()`: rondas, «no para en un fallo» y las dependencias. Probarlo offline con mutantes, como los arneses anteriores.
3. Congelar en solo lectura: código, arnés, plan y referencias releídas de la base activa.
4. Autorización expresa de la ejecución única, con los límites de la sección 5.
