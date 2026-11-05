# Latencia de E6: diagnóstico sobre las ejecuciones grabadas (sin llamadas ni cambios)

Fecha: 2026-11-05. Lectura de la evidencia ya grabada, sin cambiar código ni modelos y sin repetir nada.

**Fuentes:**
- `latencia_e6.py` → `latencia_medida.json`: llamadas en orden con segundos, tokens y coste, y etapas `[PERF]`;
- `forma_candidatos.py` → `forma_candidatos.txt`: forma de cada SQL revisado y los `verified_facts.filter_contexts`
  que recibió la comprobación por regla.

| Ejecución | Código | Registro de llamadas |
|---|---|---|
| E3a (`e3/ejecucion_2`) | antes de la integración, síntesis mini | guarda |
| V1 y V2 (`v1v2_b`) | r4 | guarda |
| H1 (`validacion_http/salida`) | r5, por HTTP | registrador |
| Manual 2 (`prueba_frontend/ejecucion_2`) | r5 | solo `[PERF]` |

**Método:**
- **Las llamadas son secuenciales:** su suma es tiempo de pared del LLM, sin solapes.
- **Las etapas `[PERF]` están anidadas** (`sql.checked_attempt` ⊃ `sql.semantic_review_total` ⊃
  `sql.operation_review`, y `sql.generate` ⊃ predicados + plan de salida + generación), así que no se suman entre sí.
- **El tiempo adicional por la revisión no concluyente** es la suma de las llamadas del 2.º intento (reparación,
  revisión de criterios, revisión de operación y comprobación por regla).
  - En la manual 2 se usan las etapas hermanas no solapadas `sql.repair` + `sql.checked_attempt` #2.

## 1. Mediciones

| | E3a | V1 | V2 | H1 | Manual 2 |
|---|---|---|---|---|---|
| Total de la petición | 183,8 s | 127,8 s | 167,7 s | 186,4 s | 177,8 s |
| LLM secuencial | 178,4 s | 120,7 s | 161,0 s | 177,3 s | — |
| Resto (catálogo, RAG, esquema, BD…) | 5,4 s | 7,1 s | 6,7 s | 9,1 s | — |
| Extracción de reglas | 58,2 s (3 páginas) | 24,3 s (2 páginas) | 0 (caché) | 0 (caché) | 0 (caché) |
| 1.ª comprobación por regla (Sol) | 42,3 s | 49,1 s | 60,3 s | 61,2 s | ≈ 61 s* |
| ¿No concluyente? (`review_errors`, `sql_errors`) | sí (7, 0) | **no** (0, 0) | sí (7, 0) | sí (7, 0) | sí (7, 0) |
| **2.º intento** (reparación + revisiones) | +52,8 s, +0,171 USD | — | +62,9 s, +0,131 USD | +73,6 s, +0,165 USD | +58,6 s |
| Síntesis | 3,1 s (mini) | 17,4 s (Sol) | 13,4 s (Sol) | 14,9 s (Sol) | ≈ 17,6 s (`[ORCH]`) |
| Coste total | 0,472 USD | 0,303 USD | 0,359 USD | 0,430 USD | — |

\* En la manual 2, `sql.operation_review` #1 = 61,1 s incluye la revisión de operación de mini (≈ 2 s).

**Tiempo habitual frente al adicional** (caché de reglas, configuración final y síntesis Sol):
- **Habitual, sin revisión no concluyente:**
  - medido en V1 sin su extracción (que solo ocurre una vez por página y versión): **≈ 103 s**;
  - coherente con lo que queda al restar el 2.º intento: V2 104,8 s, H1 112,8 s, manual 2 119,2 s;
  - **rango observado: ≈ 103-119 s.**
- **Adicional por la revisión no concluyente:** **+59-74 s y +0,13-0,17 USD**, un +50-65 % del tiempo y ≈ 37-40 %
  del coste de la petición.
  - La parte grande es la 2.ª comprobación por regla (38-54 s); la reparación SQL suma 7,6-16 s y las dos revisiones
    de mini, ≈ 4 s.
- **Frecuencia:** 4 de 5 ejecuciones de E6 con comprobación por regla necesitaron la reparación.

**Dónde se va el tiempo habitual** (V1 sin extracción, ≈ 103 s):

| Etapa | Tiempo | Peso |
|---|---|---|
| Comprobación por regla (Sol) | 49 s (42-61 en las demás) | ≈ 45-55 % |
| Síntesis (Sol) | 13-17 s | ≈ 15 % |
| Generación SQL (Sol) | 7,5-10,6 s | |
| 7 llamadas de mini (planificador, estado ×2, predicados, plan de salida, criterios, operación) | ≈ 17-21 s en total (1,2-5 s cada una) | |
| Fuera del LLM | ≈ 5-9 s | |

- **Fuera del LLM:** el catálogo de Confluence + Monday tarda 3,2-3,8 s **en cada petición** (sin caché, por
  diseño); también cuentan el esquema SQL (≈ 1,5 s, caché por petición), el embedding y RAG (≈ 1 s) y la BD (< 0,1 s).

**Tokens de la comprobación por regla** (por llamada; lo que explica su duración):
- **Salida:** ≈ 5.000-5.600 tokens visibles y solo 136-659 de razonamiento. Con ≈ 90-130 tokens/s, la salida explica
  casi toda la duración.
- **Entrada:** ≈ 10.300-12.000 tokens (35-45 reglas, SQL numerado y hechos). Caché del proveedor: 0 en la 1.ª
  revisión y ≈ 2.700 (≈ 26 %) en la 2.ª.
- **Coste:** ≈ 0,09-0,12 USD por llamada, ≈ mitad salida y mitad entrada (con la cota conservadora de entrada sin
  caché).
- **Caché de reglas:** funciona; en V2, H1 y la manual 2 no hubo `RuleExtraction`. La extracción (24-58 s) solo se
  paga la primera vez.

## 2. Por qué la revisión no pudo verificar la propagación de NULL del CASE

**Correlación medida** (`forma_candidatos.txt`):

| Forma del candidato revisado | Ejecuciones | Resultado de la comprobación |
|---|---|---|
| `CASE WHEN … THEN <intervalo> … ELSE NULL END > INTERVAL '8 hours'` | E3a, V2, H1 (1.er candidato) y manual 2 (1.er candidato, en el log) | **4/4 no concluyente** (7, 0), siempre con el mismo motivo |
| Disyunción de conjunciones booleanas (`(status IN … AND … > INTERVAL '8 hours') OR (…)`) | V1 (1.er candidato), V2 y manual 2 (reparación) | **3/3 aceptada** |
| Plantilla de reparación explícita (CASE compilados por el backend) | E3a y H1 (reparación) | **2/2 aceptada**, aunque sus `filter_contexts` también quedaron `unknown` por otro motivo |

**El hecho que recibió el revisor** (idéntico en los 4 casos):
`filter_contexts: [{"case": "CASE WHEN c . status IN …", "residual": "NULL", "context": "other",
"null_propagation": {"status": "unknown", "reason": "uso distinto de una comparación con un número en un WHERE
positivo"}}]`. Las 7 objeciones lo citan: «su exclusión depende del NULL residual del CASE. filter_contexts indica
context=other y null_propagation.status=unknown».

**Causa estructural** (`sql_operation_facts_service.py`):
1. **`_comparison_span`** solo reconoce `valor <op> número` o `número <op> valor` (`_NUMBER = \d+(\.\d+)?`).
   - `… END > INTERVAL '8 hours'` compara con un literal de intervalo, que no es un número, así que
     `_null_propagation` devuelve `unknown`.
   - **Las ramas sí habrían pasado:** `(CURRENT_TIMESTAMP AT TIME ZONE 'UTC') - c.created_at` y
     `c.closed_at - c.created_at` están en el subconjunto estricto que ya reconoce `_null_strict_columns`
     (columnas, `-`, `CURRENT_TIMESTAMP` y `AT TIME ZONE '<zona>'`).
   - **El fallo está solo en reconocer el otro lado de la comparación.**
2. **`context`** solo vale `positive_filter` para un CASE usado como condición booleana del WHERE. Un CASE de valor
   dentro de una comparación queda como `other`, aunque esté en una conjunción positiva del WHERE. La etiqueta no
   describe ese uso y el revisor la interpreta como «contexto no acreditado».

**Semántica que el hecho podría acreditar sin suponer que el SQL es correcto** (PostgreSQL, operadores de
comparación estrictos):
- si el CASE llega al residuo `ELSE NULL`, `NULL > INTERVAL '8 hours'` es NULL;
- en una conjunción de un WHERE positivo, la fila queda excluida;
- por tanto, **toda fila que no cumple ninguna rama WHEN se excluye**: fechas ausentes, guardas de inconsistencia no
  cumplidas y estados sin rama.

**Ese hecho NO acredita:**
- que las guardas WHEN correspondan a las reglas documentadas (eso sigue siendo trabajo del revisor);
- que las ramas calculen la duración correcta;
- nada sobre datos inconsistentes que sí cumplan una rama.

**No se debilita nada:** el bloqueo de un candidato con un defecto real lo da la decisión `not_implemented` con
evidencia, que no cambia.

## 3. Mejoras, por impacto, riesgo y esfuerzo

| # | Mejora | Base | Impacto esperado | Riesgo | Esfuerzo |
|---|---|---|---|---|---|
| **M1** | **Ampliar el hecho estructural:** que `_comparison_span` reconozca la comparación con una constante no nula (`INTERVAL '<literal>'`, además de números) y que el contexto describa el uso real (p. ej. «comparación que rechaza NULL en una conjunción de un WHERE positivo»), con `residual_excluded: verified` | **Medida:** el hecho es la causa citada en 4/4 rechazos; las ramas ya son estrictas. **Hipótesis:** que el revisor acepte entonces el 1.er candidato (no se ha probado; los casos de reparación explícita muestran que el revisor también acepta con hechos `unknown`) | Si la hipótesis se cumple: −59-74 s y −0,13-0,17 USD en ≈ 4 de 5 E6 (≈ 170-185 → ≈ 105-120 s) | **Bajo-medio:** es semántica de PostgreSQL y no prueba la regla documental. Hay que limitarlo a constantes literales (sin columnas, funciones ni subconsultas) y a la conjunción positiva | **Pequeño:** el servicio de hechos, pruebas sin red, mutantes y la regresión |
| M2 | Reducir la salida de la comprobación por regla (≈ 5.000 tokens): razones breves y referencias en lugar de copiar código en las reglas `implemented` | **Medida:** la salida explica la duración (≈ 90-130 tokens/s). **Hipótesis:** el recorte posible sin perder trazabilidad | −15-30 s por comprobación, en las dos si hay reparación | **Medio-alto:** es el contrato del verificador central, que ya mostró fragilidad (revisiones 13-18) | Medio, con validación real |
| M3 | Orientar la generación hacia la forma booleana | **Medida:** esa forma se aceptó 3/3 | Como M1, pero solo si el generador obedece | **Medio:** cambia el prompt de toda la generación SQL y empuja el código hacia lo que acepta el revisor, en vez de mejorar la evidencia. No lo recomiendo antes de M1 | Pequeño |
| M4 | Caché breve (TTL) del catálogo de Confluence + Monday | **Medida:** 3,2-3,8 s en cada petición | −3-4 s en **todas** las peticiones | **Medio:** hoy la disponibilidad de las fuentes se evalúa por petición (diseño explícito); habría que conservar los estados `unavailable` | Pequeño-medio |
| M5 | Síntesis con mini o con menos esfuerzo | **Medida:** Sol 13-17 s frente a mini 3 s | −10-14 s | **Alto:** Sol se eligió porque mini falló en síntesis (C5a); sería revertir una decisión validada | Pequeño, con revalidación |
| M6 | Paralelizar las revisiones de mini independientes (criterios y operación) con la comprobación por regla | **Medida:** ≈ 4 s en total | −2-4 s | Medio: cambia el orden de control (la barrera estructural y P4a) | Medio |
| M7 | Bajar el esfuerzo de razonamiento de la comprobación por regla | **Medida:** solo 136-659 tokens de razonamiento | Poco tiempo (≈ 1-5 s) | Medio-alto: es el modelo y el esfuerzo validados | Pequeño, con revalidación |
| M8 | Ordenar la entrada de la comprobación (reglas estables primero) para la caché del proveedor | **Hipótesis:** la caché fue de 0-26 % | Poco en tiempo; algo de coste de entrada | Bajo | Pequeño |

**Recomendación:**
- **M1 primero.** Es la de más impacto esperado, la causa está medida, el riesgo es bajo y el esfuerzo pequeño;
  además mejora la evidencia en vez de relajar ninguna comprobación.
- **Validación:** sin red, con los 4 candidatos grabados (debe salir `verified` en la forma CASE y seguir `unknown`
  donde corresponde), casos negativos (comparación con una columna o una función, OR en el mismo nivel, residuo
  distinto de NULL, uso fuera del WHERE) y mutantes.
- **Después, en real, dentro de A1:** E6 con el código nuevo. Su efecto en el revisor solo se puede medir así, y una
  sola ejecución no da una tasa.
- **M2 y M4,** como segundas opciones medibles.
- **M5 y M7** no se recomiendan sin una razón de exactitud.

**Lo que no está medido:**
- la tasa con varias ejecuciones (cada caso se ejecutó una vez);
- si el revisor aceptaría el candidato CASE con el hecho verificado;
- el recorte real de M2;
- el tiempo de la manual 1, que falló antes del SQL.
