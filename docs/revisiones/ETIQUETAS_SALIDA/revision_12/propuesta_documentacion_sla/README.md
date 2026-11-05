# Precisión de la documentación del SLA de Cobalto (opción I2): versión definitiva

Estado a 2026-10-29: **texto definitivo aprobado para publicar, pendiente de
publicación (versión 4)**.

- No se ha publicado en Confluence ni se ha sincronizado nada.
- No se ha modificado el código, el esquema ni los datos.
- **Texto operativo:** está en [`texto_operativo.md`](texto_operativo.md), sin
  marcadores ni historial. Es lo único que se añadiría a la sección «Cálculo
  del cumplimiento del SLA» de la página «Cobalto - Gestión de SLA», a
  continuación del texto vigente y sin modificarlo.
- **Este README es el historial de la decisión.** Contiene los requisitos
  previos, los hechos verificados, el registro de decisiones y la matriz. No
  debe publicarse en Confluence, para que el RAG no recupere historial ni
  alternativas como si fueran reglas.

**Versiones:**

| Versión | Contenido |
|---|---|
| 1 | Alternativas |
| 2 | Correcciones editoriales y metadatos |
| 3 | Decisiones D0–D8, con D7b pendiente |
| 4 | D7b decidida, D7a precisada, confirmación de E11 (D3 v2) y separación del texto operativo |

## 1. Requisitos ya documentados (citas literales, sin cambios)

| # | Cita literal |
|---|---|
| R1 | «El SLA mide el tiempo transcurrido desde la creación del caso hasta su cierre, en horas corridas.» |
| R2 | «Para casos abiertos ( OPEN o IN_PROGRESS ), el tiempo transcurrido se calcula desde la fecha de creación hasta la fecha y hora actual de la consulta.» |
| R3 | «Para casos cerrados ( CLOSED ), se calcula desde la fecha de creación hasta la fecha de cierre.» |
| R4 | «Un caso incumple el SLA cuando el tiempo transcurrido es estrictamente mayor al SLA objetivo de su prioridad. Si ambos tiempos son iguales, todavía no existe incumplimiento.» |
| R5 | «La fecha de última actualización registra cambios en el caso. No detiene ni reinicia el plazo del SLA y no debe utilizarse como sustituto de la fecha de cierre ni del momento actual.» |
| R6 | «Si faltan las fechas necesarias o son inconsistentes, no puede determinarse el cumplimiento del SLA de ese caso.» |
| R7 | «Prioridad: HIGH» y, en la línea siguiente de la tabla «Niveles de servicio», «SLA objetivo: 8 horas» (igual para CRITICAL 2, MEDIUM 24 y LOW 48) |

## 2. Hechos verificados en solo lectura (2026-10-29)

Sin LLM. Solo se imprimen metadatos y marcas de tiempo, nunca credenciales ni
filas de casos.

| Hecho | Resultado | Herramienta |
|---|---|---|
| Tipo de las fechas de `support.cases` | `created_at`, `closed_at` y `updated_at` son `timestamp without time zone`, con microsegundos. `created_at` es `NOT NULL`; `closed_at` admite NULL | `herramientas/metadatos_fechas_lectura.py` → `metadatos_fechas.json` |
| Convención histórica de zona | **No existe ninguna documentada:** no hay comentarios de columna ni de tabla, ni fragmentos indexados que mencionen una zona, y los datos simulados usan fechas sin zona | ídem |
| Zona de la sesión | `Etc/UTC`, sin ajustes por rol ni por base de datos | ídem |
| Instante de `CURRENT_TIMESTAMP` en el recorrido actual (`execute_read_only_sql`) | Inicio de la transacción de lectura que ejecuta la consulta: igual a `transaction_timestamp()`, anterior a `statement_timestamp()` y a `clock_timestamp()`, constante en la ejecución, de tipo `timestamp with time zone`. La conexión abre sin transacción (`IDLE`, `autocommit=false`), y la inicia el primer comando del ejecutor (`SET TRANSACTION READ ONLY`). Cada paso SQL tiene su propia transacción y, por tanto, su propio instante | `herramientas/instante_referencia_lectura.py` → `instante_referencia.json` |

## 3. Registro de decisiones del responsable de los datos

Todas las decisiones son de 2026-10-29.

| Decisión | Versión | Estado | Contenido |
|---|---|---|---|
| D0 · Fechas necesarias | 1 | Decidida | Abiertos (OPEN, IN_PROGRESS): `created_at` y el instante de referencia. Cerrados (CLOSED): `created_at` y `closed_at`. Si falta una, el caso es indeterminado |
| D1 · Duración negativa | 1 | Decidida | Inconsistente e indeterminada. No se convierte en cero |
| D2 · Cierre posterior al instante de referencia (CLOSED) | 1 | Decidida | Indeterminado |
| D3 · `closed_at` en abiertos | **2** | Decidida | v1: se ignora en el cálculo y su presencia no hace inconsistente el caso. **v2 (confirmación de E11):** en OPEN/IN_PROGRESS, `closed_at` no interviene **ni en el cálculo ni en la consistencia temporal**, cualquiera que sea su valor (también si es anterior a la creación) |
| D4 · Creación posterior al instante de referencia (CLOSED) | 1 | Decidida | Indeterminado |
| D5 · RESOLVED, otros estados y estado nulo | 1 | Decidida | Sin regla de cálculo definida; indeterminados. No se describen como exentos del SLA |
| D6 · Precisión | 1 | Decidida | Duración exacta, con la precisión almacenada (microsegundos), sin truncar ni redondear antes de comparar |
| D7a · Instante de referencia | **2** | Decidida | v1: un único instante de PostgreSQL para toda la consulta. **v2:** el inicio de la transacción de lectura que ejecuta la consulta, constante durante esa ejecución |
| D7b · Zona de las fechas almacenadas | **1** | **Decidida** | Los valores actuales de `created_at` y `closed_at` se interpretan como UTC. Es una **decisión explícita adoptada ahora** por el responsable de los datos simulados, **no una convención histórica verificada**. No se modifican los valores almacenados ni el esquema |
| D8 · Alcance de la lista | 1 | Decidida | Con D7b definida, la lista es exhaustiva para las inconsistencias temporales de este cálculo. No elimina las reglas de fechas ausentes, de estados sin regla ni otras dependencias documentales del SLA |

**Reglas transversales:**

- los indeterminados no cuentan como cumplidos ni como incumplidos;
- no se corrigen ni se sustituyen fechas para calcular.

**Correspondencia con el texto operativo:**

| Decisión | Párrafo de `texto_operativo.md` |
|---|---|
| D7a | «Instante de referencia» |
| D7b | «Zona horaria» |
| D0 | «Fechas necesarias» |
| D3 | «Fecha de cierre en casos abiertos» |
| D1, D2, D4 y D8 | «Fechas inconsistentes» |
| D5 | «Estados sin regla de cálculo» |
| D6 | «Medida» |
| Reglas transversales | «Tratamiento de las fechas» y «Casos indeterminados» |

El texto operativo no menciona las decisiones ni su historial.

## 4. Matriz de ejemplos con resultado esperado

**Supuestos:**

- prioridad HIGH, con objetivo de 8 h;
- `T` es el instante de referencia, el inicio de la transacción de lectura;
- las fechas almacenadas se interpretan en UTC (D7b), igual que `T`.

**Columnas:** «Incumplidos» y «Cumplidos» indican si el caso entra en cada
recuento.

| # | Estado | `created_at` (UTC) | `closed_at` (UTC) | Tiempo calculado | Resultado | Incumplidos | Cumplidos | Base |
|---|---|---|---|---|---|---|---|---|
| E1 | CLOSED | T−12 h | T−2 h | 10 h | Incumplido | Sí | No | R3, R4 |
| E2 | CLOSED | T−12 h | T−4 h | 8 h exactas | Cumplido | No | Sí | R4 |
| E3 | CLOSED | T−12 h | T−3 h 59 min 59,999999 s | 8 h + 1 µs | Incumplido | Sí | No | R4, D6 |
| E4 | CLOSED | T−12 h | T−3 h 20 min | 8 h 40 min | Incumplido (sin redondear) | Sí | No | R4, D6 |
| E5 | CLOSED | T−5 h | T−5 h | 0 h | Cumplido | No | Sí | R3, R4 |
| E6 | CLOSED | T−9 h | T exacto | 9 h | Incumplido (el cierre no es posterior a `T`) | Sí | No | R3, D2 |
| E7 | OPEN | T−10 h | NULL | 10 h | Incumplido | Sí | No | R2, R4 |
| E8 | IN_PROGRESS | T−1 h | NULL | 1 h | Cumplido | No | Sí | R2, R4 |
| E9 | OPEN | T−8 h exactas | NULL | 8 h | Cumplido (mismo `T` en toda la ejecución) | No | Sí | R4, D7a |
| E10 | OPEN | T−36 h | T−35 h | 36 h | Incumplido (`closed_at` no interviene) | Sí | No | D3 |
| E11 | IN_PROGRESS | T−2 h | T−5 h (anterior a la creación) | 2 h | Cumplido. `closed_at` no interviene en el cálculo ni en la consistencia (confirmado) | No | Sí | D3 v2 |
| E12 | OPEN | T−1 h | T+10 h (posterior a `T`) | 1 h | Cumplido (`closed_at` no interviene) | No | Sí | D3 v2 |
| E13 | CLOSED | T−12 h | NULL | — | Indeterminado | No | No | D0 |
| E14 | OPEN | NULL | NULL | — | Indeterminado. Hoy no puede darse: `created_at` es `NOT NULL` | No | No | D0 |
| E15 | CLOSED | T−2 h | T−5 h | −3 h | Indeterminado (no se convierte en 0) | No | No | D1 |
| E16 | OPEN | T+3 h | NULL | −3 h | Indeterminado | No | No | D1 |
| E17 | CLOSED | T−2 h | T+10 h | — | Indeterminado | No | No | D2 |
| E18 | CLOSED | T+1 h | T+20 h | — | Indeterminado | No | No | D2, D4 |
| E19 | CLOSED | T+2 h | T+1 h | — | Indeterminado | No | No | D1, D2, D4 |
| E20 | RESOLVED | T−20 h | NULL | — | Indeterminado (sin regla de cálculo; no «exento») | No | No | D5 |
| E21 | RESOLVED | T−20 h | T−15 h | — | Indeterminado | No | No | D5 |
| E22 | Otro estado (p. ej. CANCELLED) | T−20 h | — | — | Indeterminado | No | No | D5 |
| E23 | Estado nulo | T−20 h | — | — | Indeterminado | No | No | D5 |
| E24 | OPEN | Almacenado 04:00:00 (sin zona → UTC) | NULL | `T` = 12:00:00 UTC → 8 h | Cumplido | No | Sí | D7b, R4 |
| E25 | OPEN | Almacenado 03:59:59.999999 (UTC) | NULL | `T` = 12:00:00 UTC → 8 h + 1 µs | Incumplido | Sí | No | D7b, D6 |
| E26 | Cualquiera | — | — | — | `updated_at` no interviene en ningún caso | — | — | R5 |

## 5. Efecto en el sistema una vez publicado (sin cambios ahora)

- **Llegada al sistema.** Tras publicar `texto_operativo.md` y sincronizar de
  forma incremental (`POST /api/confluence/sync`, nunca `embed_confluence`), la
  búsqueda documental recupera estas reglas. El revisor puede citarlas
  literalmente.
- **`inconsistent_data` se puede comprobar contra una lista cerrada** (D8).
- **Zona horaria.** Hoy, el SQL que resta las fechas de `CURRENT_TIMESTAMP` las
  interpreta con la zona de la sesión, que es `Etc/UTC`. Con D7b eso coincide
  con la regla, pero la coincidencia **depende de la configuración de la
  sesión**. Una implementación que deba cumplir D7b con independencia de la
  sesión tendría que expresarlo en el SQL. **No se ha cambiado código.**
- **El SQL candidato de la ejecución `0c09a753accd` (`sql-3c8789f2fee567cc`)
  no cumpliría el texto nuevo.**
  - Cumple D3 y no cuenta las duraciones negativas como incumplidas.
  - Contaría como incumplidos los casos de D2 y D4 (E17, E18).
  - Un recuento de cumplidos con `<= 8` contaría como cumplidas las duraciones
    negativas (E15, E16).
  - No se ha probado.
- **Sin reglas en el código:** ninguna regla temporal en el código ni en los
  prompts, y ninguna excepción para Cobalto ni para esta pregunta.

**Pasos siguientes, con autorización:**

1. publicar `texto_operativo.md` en Confluence;
2. sincronizar de forma incremental;
3. comprobar en solo lectura que el fragmento indexado contiene el texto;
4. después, una única validación real de E6.
