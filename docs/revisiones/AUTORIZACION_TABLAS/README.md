# Autorización de tablas en `sql_validator.py`

Estado a 2026-10-30: **corregido y probado localmente** (1074/1074, con revisores y bases simulados; sin ejecutar las consultas de prueba). **No es una auditoría completa de seguridad SQL**: cubre la extracción y autorización de las relaciones referenciadas por `validate_sql`; las limitaciones de la última sección siguen vigentes.

- Las consultas no se ejecutaron contra la base: solo se validó su texto.
- Sin llamadas al LLM, escrituras operacionales ni cambios en Confluence.
- E6 sigue **pendiente de validación real**; su consulta real no se repitió.

## Reproducción con el código anterior

Registro de prueba con un dominio cuya única tabla autorizada es
`public.invoices`. `validate_sql` se llama sin base de datos:

| Consulta | Antes |
|---|---|
| `… JOIN support.cases c …` | Rechazada (`support.cases`) |
| `… JOIN support."cases" c …` | **Aceptada** (`tables_used = ['public.invoices']`) |
| `… JOIN cases c …` | **Aceptada** (`tables_used = ['public.invoices']`) |

**Causa:** la única extracción era la expresión regular
`\b(?:FROM|JOIN)\s+[a-zA-Z_]\w*\.[a-zA-Z_]\w*`. No reconocía:

- identificadores entre comillas;
- nombres sin esquema;
- listas separadas por comas;
- `TABLE` ni `INTO`;
- comentarios dentro del nombre.

**Consecuencia:** lo que no reconocía quedaba **fuera** del control en lugar de
bloquearse. Además, trataba como tablas los `FROM` dentro de literales y
comentarios.

La misma reproducción sobre la versión anterior reconstruida da el mismo
resultado.

## Corrección (general, sin excepciones)

**Análisis por lexemas.** `relation_references(sql)` analiza la consulta con el
lexer existente: literales, comentarios e identificadores entre comillas son
opacos. Es una referencia a una relación cada posición donde PostgreSQL espera
una relación:

- tras `FROM` (salvo en `EXTRACT/SUBSTRING/TRIM/OVERLAY(… FROM …)` y en
  `IS [NOT] DISTINCT FROM`);
- tras `JOIN`;
- tras cada coma de la lista `FROM` del mismo nivel;
- tras `TABLE` e `INTO`.

**Resolución de cada referencia:**

| Forma | Resultado |
|---|---|
| `esquema.tabla`, con o sin comillas (sin comillas, en minúsculas; entre comillas, literal) | Tabla cualificada; se coteja con el registro del dominio |
| Nombre sin esquema que es un **CTE visible** en esa posición | Se acepta |
| `( … )` que empieza por `SELECT`, `WITH`, `VALUES` o `TABLE` (subconsulta o tabla derivada; también `LATERAL ( … )`) | Se acepta; su contenido se analiza igual |
| `( … )` que no empieza así: conjunto de relaciones entre paréntesis (`(a JOIN b ON …)`, anidable) | Se desciende hasta su primera relación, que se resuelve como cualquier otra. Los `JOIN` interiores ya son posiciones de relación. Un grupo con una coma a su propio nivel, o sin cerrar, se **bloquea** |
| Nombre sin esquema que no es un CTE visible | **Se bloquea**: no se confía en el `search_path` |
| Tres o más partes, función en `FROM` (`generate_series`, `ROWS FROM`, funciones `LATERAL`), lexema que no es identificador | **Se bloquea** |
| SQL que no se puede analizar (literal o comentario sin cerrar) | **Se bloquea** |

**Alcance de un CTE:** es visible en el `WITH` de su nivel, en la consulta
principal y en los CTE posteriores.

- No es visible en su propio cuerpo ni en los anteriores, salvo con `RECURSIVE`
  en su propio cuerpo.
- Tampoco fuera del paréntesis que contiene ese `WITH`.

**Mensaje de rechazo.** Mantiene el prefijo anterior («La consulta utiliza
tablas no autorizadas para el dominio …») y enumera juntas las tablas
cualificadas no autorizadas y las relaciones no acreditables, con su motivo.

**Interfaz:** `extract_tables` mantiene su firma (devuelve las tablas
cualificadas). No hay ninguna excepción por proyecto, tabla ni pregunta.

## Hueco detectado en la revisión: JOIN entre paréntesis (corregido)

**El hueco.** La primera versión trataba todo `(` en posición de relación como
una subconsulta y no lo resolvía. Con `public.invoices` como única tabla
autorizada, estas consultas se **aceptaban**: `support.cases` (con o sin
comillas) no se detectaba y el `JOIN public.invoices` interior sí:

- `SELECT i.* FROM (support.cases AS c JOIN public.invoices AS i ON TRUE);`
- `SELECT i.* FROM (support."cases" AS c JOIN public.invoices AS i ON TRUE);`

Se reprodujo localmente, sin ejecutarlas. El original anterior a la
corrección también las aceptaba, porque su expresión regular no veía
`support.cases` tras `(`.

**Corrección:** `(` solo es una subconsulta si empieza por
`SELECT/WITH/VALUES/TABLE`. Si no, es un conjunto de relaciones entre
paréntesis y se resuelve su primera relación, también en grupos anidados.
Lo que no se puede analizar de forma segura se bloquea expresamente:

- un grupo con una coma a su propio nivel;
- un paréntesis sin cerrar;
- un contenido que no es un identificador.

## Pruebas (`verificar_autorizacion_tablas.py`, nueva hoja)

**Recuento.** Antes dije «52 casos». **Era incorrecto.**

- **Primera versión:** **7 métodos de prueba** (por eso el total pasó de 1064
  a 1071, porque `unittest` cuenta métodos y no `subTest`). Contenían
  **49 casos**: 3 + 25 + 1 + 1 + 15 + 3 + 1.
- **Con la corrección de los paréntesis:** se añaden **3 métodos** con
  **19 casos** (11 rechazos, 7 aceptaciones y 1 de resolución). En total,
  **10 métodos y 68 casos**.

| Método | Casos (`subTest`) |
|---|---|
| `test_reported_cases` | 3 |
| `test_other_forms_of_an_unauthorized_relation` | 25 |
| `test_unparsable_sql_is_rejected` | 1 |
| `test_reasons_are_reported` | 1 |
| `test_unauthorized_relation_inside_parentheses_is_rejected` | 11 |
| `test_all_authorized_relations_inside_parentheses_are_accepted` | 7 |
| `test_the_first_inner_relation_is_resolved` | 1 |
| `test_legitimate_queries` | 15 |
| `test_recorded_and_corrected_sla_queries` | 3 |
| `test_extract_tables_keeps_its_interface` | 1 |

**Paréntesis, rechazos:**

- los dos casos registrados;
- tabla no autorizada a la derecha;
- grupos anidados, con la tabla en el primero y en el más profundo;
- grupo tras `JOIN`, tras una coma y tras `LATERAL` sin `SELECT`;
- nombre sin esquema dentro del grupo;
- subconsulta no autorizada dentro del grupo;
- coma dentro del grupo.

**Paréntesis, aceptaciones:**

- grupo y grupo anidado con tablas autorizadas;
- subconsulta entre dobles paréntesis;
- grupo con subconsulta;
- dos tablas autorizadas del dominio `cobalto`;
- `VALUES`;
- `USING (id, code)`, cuya coma es interior y no cuenta como lista.

**Rechazos de la primera versión:**

- **Los tres casos registrados.**
- **Formas del nombre:** esquema y tabla entre comillas, solo el esquema entre
  comillas, mayúsculas sin comillas, `public."Invoices"`, espacios y
  comentarios dentro del nombre.
- **Listas:** coma en la lista `FROM` y coma tras un `JOIN … ON`.
- **Subconsultas:** en `WHERE`, escalar, tabla derivada, `LATERAL`,
  `(TABLE …)` y `UNION`.
- **CTE:**
  - CTE sobre una tabla no autorizada;
  - nombre sin esquema aunque exista una tabla autorizada con ese nombre;
  - CTE no recursivo que se referencia a sí mismo;
  - CTE fuera de su alcance;
  - CTE posterior usado en uno anterior.
- **Otras formas no acreditables:** tres partes, funciones en `FROM` (también
  `LATERAL` y `ROWS FROM`), `SELECT INTO` y SQL que no se puede analizar.

**Aceptaciones de la primera versión:**

- **Formas del nombre:** tabla simple, comillas, alias y `ONLY`.
- **CTE:** simple, entre comillas, encadenados, con columnas y `MATERIALIZED`,
  y recursivo.
- **Subconsultas y tablas derivadas.**
- **Sintaxis con `FROM` que no es una relación:**
  `EXTRACT/SUBSTRING/TRIM … FROM`, `IS NOT DISTINCT FROM`, `FETCH … ROWS ONLY`,
  y `FROM`/`JOIN` dentro de un literal o un comentario.
- **Consultas de E6:** el SQL corregido de la revisión 13 y los dos candidatos
  registrados de `c7e2c0b7f2df`.

**Además:**

- el script manual `scripts/test_sql_validator.py` (solo `validate_sql`, sin
  base de datos) da 11 de 11;
- la suite anterior pasa sin cambios.

## Resultados

| Estado | Resultado |
|---|---|
| Anterior | 1064 de 1064 (`../ETIQUETAS_SALIDA/revision_13/implementacion/regresion.txt`). Con el código nuevo y sin la suite nueva, la regresión completa siguió en 1064 de 1064 |
| Primera versión con la suite nueva | 1071 de 1071 (7 métodos nuevos) |
| Con la corrección de los paréntesis | **1074 de 1074**, en la cadena y en todas las clases; sin nombres de `TestCase` repetidos; 1074 métodos `def test_` |

`AUTORIZACION_TABLAS.diff`: `sql_validator.py`, frente al original
reconstruido (que reproduce el defecto), y la suite nueva.

## Alcance y limitaciones

- **Es un analizador léxico, no un parser completo de PostgreSQL.** Lo que no
  reconoce como posición de relación no se ve. Las formas cubiertas son las
  de la tabla anterior; ante una forma desconocida en una posición de
  relación, bloquea.
- **Relaciones no autorizadas que siguen fuera de este control:**
  - funciones en expresiones (por ejemplo `pg_read_file(…)` en el `SELECT`);
  - referencias indirectas (vistas o funciones que leen otras tablas);
  - conversiones como `'support.cases'::regclass`.
  - **Mitigación:** la transacción de solo lectura con `statement_timeout`, y
    los permisos del usuario de base de datos, que no se han revisado aquí.
- **Nombres sin esquema bloqueados:** se bloquean aunque el `search_path` los
  resolviera a una tabla autorizada. Una consulta legítima sin esquema se
  rechaza; las pautas de generación ya piden nombres cualificados.
- **Palabras prohibidas:** la comprobación anterior (`INSERT`, `DROP`, etc.)
  no cambia. Sigue buscando en todo el texto, también en literales, así que
  puede dar falsos positivos.
- **E6:** no se ha repetido la consulta real y sigue pendiente de validación.
