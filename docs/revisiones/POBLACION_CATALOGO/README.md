# D13: identificación de la entidad frente a restricciones de pertenencia

Estado: **corregido parcialmente; probado localmente**, con el intérprete y
los revisores LLM simulados. Sin validación real.

- **Garantía estructural:** se acredita en la vía SQL estructurada.
- **Regla sobre palabras de `population`:** es solo una protección léxica.

## Diagnóstico

### Evidencia real (rondas 3 a 6, `EJECUCION_REAL_2026-10-28/`)

| Petición | `population` guardada | Texto del registro |
|---|---|---|
| "…las facturas de Atlas…" | "Facturas electrónicas procesadas por Atlas." | Descripción literal de `public.invoices` |
| "Lista todos los intentos de movimiento de Boreal." | "Intentos de procesamiento o sincronización de los movimientos con el WMS de Boreal." | Descripción de `public.movement_attempts` |

En esas rondas, el binding de `population` tenía `conditions=[]`: la
descripción **no llegó a restringir el SQL**. Apareció como texto del criterio
y en la explicación ("Criterios aplicados: Facturas electrónicas procesadas…").

### Dónde está el riesgo

1. **El texto entra legítimamente.** El intérprete recibe en
   `sql_capabilities` las descripciones del registro para identificar la
   entidad. La identificación por catálogo o contexto es legítima: el
   usuario no tiene que escribir la descripción completa.
2. **Riesgo de restricción.** En la vía estructurada, el compilador solo
   comparaba con la `statement` las **cifras** de un criterio de usuario. Un
   valor categórico (por ejemplo, `status = 'PAID'`) no se contrastaba con
   ningún texto. Si `population` lleva texto del catálogo ("procesadas"),
   nada determinista impedía que una condición dentro de `population` se
   apoyara en él. Tampoco impedía una condición positiva sobre un valor que
   el usuario niega.
3. **Explicación.** `SQLService._execute_checked` concatenaba todas las
   `statement` como "Criterios aplicados", incluida la de `population`
   aunque no ejecutara ninguna condición.

### Revisión 1 (retirada): subsecuencia ordenada de palabras de la petición

`revision_1/` y `suite_contra_revision_1.txt`.

- **No garantizaba la selección.** Omitir "no" en "facturas **no**
  rechazadas" daba una subsecuencia válida ("facturas rechazadas").
- **Rechazos innecesarios:**
  - la population "Casos de soporte de Cobalto" en las pruebas originales,
    aunque el registro describe `support.cases` como "Casos o solicitudes de
    soporte de clientes";
  - las referencias de contexto;
  - la population real de identificación.
- **Retrocambios de pruebas:** obligó a cambiar una pregunta de prueba y una
  decisión registrada. Ambas pruebas se **restauraron sin cambios**: cambiar
  la pregunta no demostraba que el comportamiento anterior fuera incorrecto.

## Corrección (revisión 2)

| Capa | Dónde | Qué acredita | Qué NO acredita |
|---|---|---|---|
| **Estructural: acreditación de condiciones** | `compile_structured_query` | Una condición dentro de `population` (origen usuario) necesita un `value_quote` literal en su `evidence_quote` (texto del usuario), nunca en su `statement`. Una condición positiva (`eq`/`in`) se rechaza si el usuario niega el valor citado (`NEGATION_BEFORE`, léxico existente). | La vía SQL completa (no estructurada), que depende de la revisión LLM |
| **Explicación** | `SQLService._execute_checked` | La identificación va entre paréntesis (`sobre public.invoices (…)`). "Criterios aplicados" solo lista criterios que ejecutan condiciones (population solo si las tiene), o "ninguno además de la entidad". | — |
| **Protección léxica** | `identification_population` en `merge_analysis_change` | Cada palabra de contenido de una population nueva o modificada procede de: la petición; la population vigente o la de otro ámbito activo (contexto); el nombre y la descripción registrados de la entidad; el dominio o el proyecto. Se ignoran artículos, preposiciones y conjunciones, **nunca** negaciones. | No es una garantía de conservación de la selección: no comprueba el orden ni que una condición omitida figure en otra key |

**Omisiones.** Si `population` omite una condición y existe una key propia
que la ejecuta, la selección se conserva: lo verifican el SQL y las pruebas.
Si el intérprete omite la condición **sin** crear una key, ninguna capa
determinista lo detecta; depende de la revisión LLM del estado. Una prueba
deja documentada esta limitación.

## Pruebas (`verificar_poblacion_catalogo.py`, 15 pruebas con subcasos)

**Real:**

- `AnalysisStateService.resolve`;
- `merge_analysis_change`;
- la preparación del orquestador hasta la consulta enlazada;
- `compile_structured_query`;
- la explicación de `_execute_checked`;
- `scope_descriptions`.

**Simulado:**

- el intérprete, que reproduce el comportamiento real copiando la
  descripción recibida;
- los revisores LLM;
- la revisión de operación;
- PostgreSQL.

**Grupos de pruebas:**

- **Identificación:**
  - la descripción llega al intérprete;
  - la population real se acepta como identificación y el SQL no tiene
    `WHERE`;
  - la **pregunta original** de `verificar_prioridad_desconocida_atomica`
    (sin "de soporte") resuelve "Casos de soporte de Cobalto" desde el
    registro;
  - una referencia de contexto a otra entidad ("¿Y sus reaperturas?") se
    acepta;
  - se rechazan las palabras sin fuente ("urgentes", "2026", "sin
    respuesta") y una population de solo palabras funcionales.
- **Restricciones (se verifica el SQL):**
  - el texto del catálogo no acredita una condición;
  - el texto del usuario sí la acredita;
  - un valor negado no puede ser una condición positiva;
  - la negación en su propia key se ejecuta (`status <> 'REJECTED'`);
  - el filtro explícito y el seguimiento conservan la selección;
  - con dos descripciones distintas, el SQL es idéntico y ninguna acredita
    condiciones;
  - los criterios documentales conservan su redacción y su `origin`;
  - **limitación documentada:** una condición omitida sin key amplía la
    selección.
- **Explicación:** restricciones separadas de la identificación; sin
  restricciones, "ninguno además de la entidad" y "sin filtros adicionales".

**Comparación** (`suite_contra_*.txt`):

| Versión | Resultado de la suite |
|---|---|
| Código original | 8 fallos: palabras sin fuente aceptadas, catálogo que acredita condiciones, valor negado aceptado, explicación mezclada |
| Revisión 1 | 7 fallos y 8 errores: rechaza la identificación legítima y el contexto; no impide los riesgos estructurales |
| Revisión 2 | 15 de 15 |

**Regresión acumulada:** 876 de 876, en la cadena y en todas las clases.

## Ajustes de pruebas anteriores

- **Restaurados sin cambios:** `verificar_prioridad_desconocida_atomica.py`
  y `verificar_salida_peticion.py`, idénticos al código anterior a D13. Pasan.
- **`verificar_conservacion_seleccion.py`:** se completa un dato. La
  condición histórica `status IN ('OPEN','IN_PROGRESS')` dentro de
  population cita ahora `value_quote='abiertos'`, que es literal en su
  `evidence_quote` 'casos abiertos'. La nueva garantía exige esa cita; las
  aserciones no cambian.

## Archivos

- `backend/app/services/analysis_state_service.py`
- `backend/app/services/structured_sql_service.py`
- `backend/app/services/sql_service.py`
- `verificar_conservacion_seleccion.py`
- `verificar_poblacion_catalogo.py`: hoja de la cadena.

Diff aislado frente al código anterior a D13: `POBLACION_CATALOGO.diff`
(441 líneas, 5 archivos).

## Límites

- **Omisión sin key:** si el intérprete omite una condición o negación y no
  crea una key, la selección se amplía. Depende de la revisión LLM.
- **Vía SQL completa:** sin garantía estructural; una restricción inventada
  depende de la revisión de criterios y de operación (LLM).
- **Otros criterios de usuario:** sus valores categóricos siguen sin
  contrastarse con texto del usuario. Solo se cubre `population`; ampliarlo
  sería otro hallazgo.
- **La protección léxica:**
  - acepta palabras de la descripción de la entidad, por lo que no distingue
    descripción de condición en el texto; la garantía está en la
    acreditación de condiciones;
  - la lista de palabras funcionales es para español e inglés.
- **Detección de negación:** léxica (`NEGATION_BEFORE`, ventana de dos
  palabras). No cubre negaciones lejanas ni formulaciones sin esas palabras.
- **Sin validación real.**
