# Medición de E6 completo por POST /api/query con referencia_r7: resultado

**Ejecución:** 2026-11-05, una vez, con la preparación del commit `6317322` y el código `referencia_r7` (huella `43fbdd40…`).

**Autorización:** como máximo 3 ejecuciones en conversaciones nuevas, 60 intentos con los reintentos del SDK y tope efectivo
de 3,50 USD. Sin cambios de código ni de criterios y sin repeticiones añadidas.

**Antes de ejecutar:** se detuvieron solo los procesos identificados del 8001 (PID 26572 y su padre 8972, arrancados a las
15:35 con r6). El frontend del 5173 no se tocó.

**Evidencia:** `salida/` (por ejecución: respuesta HTTP, resultado interno, SQL, log, llamadas y contraste; `registro/`,
`servidor.log`, `resumen.json`, `analisis.json`, `consola.txt`).

## Resultado: 3 de 3 ejecuciones pasan todos sus criterios, sin segundo intento

| | E6_r1 | E6_r2 | E6_r3 |
|---|---|---|---|
| **Criterios de E6** | 15/15 | 15/15 | 15/15 |
| Matriz v6, UTC / Lima | 30 / 30 | 30 / 30 | 30 / 30 |
| Contraejemplos E2 | 15/15 | 15/15 | 15/15 |
| Complementos e identidad | 7/7, conservada | 7/7, conservada | 7/7, conservada |
| Filas | Luis Mendoza 4, Diego Salazar 3, José Castro 3 | igual | igual |
| Respuesta HTTP | 200, `success`, sin error | igual | igual |
| **Forma del 1.er SQL** | booleana (`OR` de conjunciones) | **`CASE … ELSE NULL END > INTERVAL`** | booleana |
| `null_propagation` | sin CASE residual | **`verified`** | sin CASE residual |
| **Inicial o reparación** | aceptación inicial (0, 0) | **aceptación inicial (0, 0)** | aceptación inicial (0, 0) |
| **¿Evalúa M1?** | no | **sí** | no |
| Páginas de reglas (todas en caché) | 524322, 524330, 98518 (35 reglas) | igual | 295216, 524330, 98518 (45 reglas) |
| **Tiempo total** | **90,4 s** | **90,4 s** | **82,3 s** |
| **Llamadas** (mini / Sol) | 10 (7 / 3) | 10 (7 / 3) | 10 (7 / 3) |
| Reintentos del SDK | 0 | 0 | 0 |
| **Coste** | 0,2544 USD | 0,2140 USD | 0,2337 USD |

**Total: 30 de 60 intentos, 0,7021 USD** de uso registrado, reserva imputada 0, tope no alcanzado. Sin correcciones del
intérprete, de síntesis ni de fragmentos, y sin extracción de reglas. `documentary_rules` sin cambios; `conversation_turns`
+3 (400). Gasto real acumulado: ≈ 13,32 + 0,70 ≈ **14,02 USD**, más las pruebas manuales (sin registro).

### Desglose sin solapamientos

Suma de llamadas secuenciales más el resto del tiempo de la petición; no se suman etapas `[PERF]` anidadas.

| Parte | E6_r1 | E6_r2 | E6_r3 | Peso medio |
|---|---|---|---|---|
| Comprobación por regla (Sol) | 38,3 s | 43,3 s | 39,8 s | 46 % |
| Síntesis (Sol) | 13,0 s | 14,8 s | 10,5 s | 15 % |
| Generación SQL (Sol) | 7,0 s | 6,9 s | 7,5 s | 8 % |
| Planificador (mini) | 4,2 s | 2,9 s | 3,1 s | 4 % |
| Estado, 2 llamadas (mini) | 3,9 s | 3,5 s | 3,0 s | 4 % |
| Plan de salida (mini) | 3,1 s | 2,8 s | 2,7 s | 3 % |
| Revisión de operación (mini) | 3,0 s | 2,5 s | 2,6 s | 3 % |
| Revisión de criterios (mini) | 2,9 s | 2,4 s | 2,4 s | 3 % |
| Predicados (mini) | 2,4 s | 2,3 s | 2,5 s | 3 % |
| **LLM secuencial** | **77,8 s** | **81,5 s** | **74,3 s** | 89 % |
| **Fuera del LLM** | **12,6 s** | **8,9 s** | **8,0 s** | 11 % |
| **Total** | **90,4 s** | **90,4 s** | **82,3 s** | |

Fuera del LLM se midió: catálogo 3,7-4,4 s, esquema SQL 2,0-2,4 s, RAG 1,2-1,5 s y BD < 0,1 s.

## Latencia medida frente a ahorro atribuible a M1

**Medido:** E6 tarda **82-90 s** en estas 3 ejecuciones, con r7. Las referencias anteriores eran 103-119 s sin 2.º intento y
167-186 s con él.

**Ese descenso NO se puede atribuir entero a M1. Tiene tres causas distintas:**

| Causa | Efecto | Atribución |
|---|---|---|
| **M1:** evita el 2.º intento cuando el 1.er SQL es `CASE … > INTERVAL` | Solo E6_r2: ≈ −55-74 s y ≈ −0,13-0,17 USD | **Estimación:** esa ejecución no tiene brazo sin M1. Base: 6/6 «antes» no concluyentes en la comparación y 4/4 en las grabaciones; +59-74 s medidos antes y ≈ 55 s con los tiempos de esta misma ejecución |
| **La forma booleana** elegida por el generador | E6_r1 y E6_r3 no habrían necesitado reparación tampoco sin M1 (V1 ya la aceptó) | **Nada es de M1**: 0 s atribuibles en estas dos |
| **Proveedor más rápido:** el revisor fue a 129-140 tokens/s, frente a 89-114 en V1, V2, H1 y las comparaciones | Con ≈ 5.500 tokens, ≈ 40 s frente a 48-61 s | **Tampoco es de M1.** Explica buena parte de la distancia con la referencia de 103-119 s |

**Lectura fijada de antemano:**
- **E6_r2** (`CASE … > INTERVAL`, aceptado sin 2.º intento) es **evidencia a favor de M1 en el flujo completo**.
- **E6_r1 y E6_r3 no evalúan M1:** solo miden latencia y exactitud de la forma booleana.

## Límites

- **M1 se evaluó en una sola ejecución del flujo completo.** La forma CASE salió 1 vez de 3 (antes, 4 de 5): el reparto lo decide
  el generador, y el ahorro medio real depende de él.
- **Sin brazo de control simultáneo:** las referencias anteriores son de otras horas, con otra velocidad del proveedor.
- **3 ejecuciones dan una señal, no una tasa.** No se volvió a probar el caso con 2.º intento.
- **Coste:** con las tarifas de cota del registrador; depende de la caché del proveedor.
- **La comprobación por regla sigue siendo casi la mitad del tiempo:** M2 no se ha implementado.

Sin cambios de producción ni de criterios. Sin fusión con `main`.
