# E2 — corrección del arnés y de `_explained` (sin llamadas; sin recongelar)

Fecha: 2026-11-01. La ejecución 1 (`ejecucion/`) sigue intacta y registrada como fallida; el arnés, el
evaluador, las pruebas y `documentary_rule_check_service.py` con que se ejecutó están en
`ejecucion/base_arnes/` (sha256 iguales a su congelación). Su congelación (`congelado/`) tampoco se toca.
Diff: `CORRECCION_E2.diff` (respecto de `base_arnes`, más la clase de pruebas nueva de la cadena).

## 1. Arnés: entradas del revisor por el recorrido real de producción

El arnés ya no prepara esquema, hechos ni petición. `production_inputs` ejecuta
`validate_sql_semantics` (producción) con la pregunta completa del registro real, su contexto de
dependencias, la revisión de predicados y la decisión de orden registradas, e intercepta la llamada de
producción a `check_rules`, guardando sus argumentos exactos. La llamada real de E2 es `check_rules` de
producción con esos argumentos. Para llegar ahí sin LLM:

- revisión de criterios del usuario y de operación: respuestas fijas (stub; nunca se envían). La de criterios
  cita la línea de `FROM support.cases c` y la de `c.priority = 'HIGH'`; producción resuelve esos fragmentos
  (los usa `decide` en la exhaustividad). No entran en la petición del revisor documental (prueba).
- reglas: el almacén de producción se sustituye por uno en memoria con la estructura de cada página (HTML de
  E1-R1) y la extracción de la ronda; si producción pidiera una extracción, falla.

Consecuencias frente a la ejecución 1 (todas eran desviaciones del arnés):

| | Ejecución 1 | Ahora (producción) |
|---|---|---|
| `schema` | texto de `build_sql_context` | dict de `get_domain_schema` |
| `temporal_context` | `unknown` (`'str' object has no attribute 'get'`) en las 13 | resuelto en las 13 (`CURRENT_TIMESTAMP` = inicio de la transacción; referencias con y sin `AT TIME ZONE`) |
| `grouping_identity` | degradado | `verified` (12) y `unknown` legítimo en 07 (agrupa por nombre) |
| Páginas con reglas | solo 524330 | 524330, 98518 y 524322 (las de la evidencia registrada); 524322 solo tiene informativas: 25 + 8 = 33 reglas comprobables |
| Fragmentos del usuario | sustituto fijo | resueltos por producción |

`validate_inputs` rechaza (sin llamar) un esquema que no sea el dict del dominio, un `temporal_context` sin
resolver, un `grouping_identity` degradado por un error de tipo o reglas que no cubran todas las páginas; un
fallo de producción antes de la comprobación se informa como `E2InputError`. El evaluador atribuye unidades
solo en la página del SLA (los ids de unidad se repiten entre páginas): negar una regla de 98518 es motivo falso.

Observación (no se cambia): los hechos no reconocen `timezone('UTC', col)` como zona; en SQL 04 sus dos
referencias figuran sin `AT TIME ZONE`. Es literal, pero puede inducir una negación falsa en un correcto; E2
lo medirá.

## 2. `_explained` (producción): defecto reproducido y corrección mínima

Reproducción aislada (`reproducir_explained.py` → `reproduccion_explained.json`), con la respuesta real
grabada de SQL 13: el revisor citó la exclusión exacta (línea 16, 29 lexemas) y, para «Casos indeterminados»
(b21) implementada, todo el WHERE (líneas 16-23, 94 lexemas). Con el `decide` de la ejecución 1 la exclusión
quedó «explicada» por contención → revisión no concluyente; con la corrección → «Exclusión no prevista por una
lista exhaustiva» (error del SQL).

Corrección (`documentary_rule_check_service._explained`, +20/−7 líneas): una exclusión de más se considera
explicada solo si todo su código (salvo conectores) queda cubierto por fragmentos que explican y que están
**dentro** de ella (la misma condición o una parte), quitando conectores de sus extremos (`WHERE c.x = 1`
equivale a `c.x = 1`). Un fragmento **más amplio que la contiene** ya no la explica. Una coincidencia
exacta tampoco la justifica: las tres salidas siguen siendo errores de la revisión (no concluyente), nunca
aceptación; el mensaje de «otras reglas» dice ahora que la revisión se contradice y que eso no justifica la
exclusión. No cambia qué es un rechazo del SQL salvo que convierte en rechazo lo que antes una cita de bloque
dejaba en no concluyente. Sin reglas de Cobalto.

Controles (`ReglasExclusionCitadaTests`, 6, y las 5 de exhaustividad conservadas sin cambios):

| Caso | Resultado |
|---|---|
| exclusión injustificada dentro de un WHERE citado por otra regla | Exclusión no prevista (rechazo) |
| exclusión injustificada dentro de un WHERE citado por la revisión de criterios | Exclusión no prevista (rechazo) |
| coincidencia exacta con la cita de otra regla | no concluyente (contradicción), sin rechazo ni aceptación |
| filtro legítimo del usuario citado exactamente o con `WHERE` | no concluyente («filtro del usuario»), sin rechazo |
| restricción legítima de la documentación (caso del conjunto) citada por sus miembros | no concluyente («caso del propio conjunto») |
| restricción legítima citada solo dentro de un bloque | **rechazo** (consecuencia documentada) |

Consecuencia que debes conocer: si el revisor declara por error una exclusión de más sobre una restricción
legítima que nadie cita como tal condición (solo dentro de un bloque), ahora el SQL se rechaza (motivo falso
medible en E2) en lugar de quedar no concluyente. Es más estricto, no más permisivo.

## 3. Pruebas y controles

- `prueba_e2_offline.py` (v2): 17/17 — recorrido de producción (esquema dict, tres páginas, solo dos llamadas
  stub), esquema de tipo incorrecto rechazado en dos puntos (producción falla; un texto que llegara a la
  comprobación), hechos degradados rechazados, `temporal_context` y `grouping_identity` fijados para 01, 04, 06
  y 07, petición idéntica a la que envía `check_rules` sin marcas de evaluación, atribución por página,
  páginas obligatorias, paradas, límites, guarda y esquema cambiado.
- `mutantes_e2.py` (v2): 16/16 detectados (`mutantes_e2_v2_resultado.txt`); dos sobrevivieron en la primera
  pasada (página ignorada, páginas sin verificar) por falta de prueba y se añadieron.
- Producción: regresión completa 1220 pruebas, 1183 aprobadas, 37 archivadas, 0 fallidas; mutantes de
  `_explained` 4/4 detectados por su prueba (cita amplia que explica, sin recorte de conectores, filtro del
  usuario como exclusión, caso del conjunto como exclusión) — `mutantes_explained_resultado.txt`.

## 4. Antes de recongelar (no hecho)

Recongelar en `congelado_2/` (lectura del esquema por producción; sin LLM) y pedir autorización para la
ejecución 2 de E2: 39 llamadas; peor caso 0,535-0,543 USD por llamada (33 reglas); esperado ≈ 0,085-0,12 por
llamada (ejecución 1: 0,071-0,094 con 25 reglas) → ≈ 3,3-4,7 USD; tope propuesto 8,00 USD. Mismas reglas de
parada y criterios (`criterios_e2.json` sin cambios).

## 5. Ronda 2 (sin llamadas; sin recongelar): timezone() en los hechos y exclusión de más acreditada

Diff: `CORRECCION_E2_ronda2.diff` (base: `ejecucion/base_arnes/`, que ahora incluye también
`sql_operation_facts_service.py`, idéntico al congelado en la ejecución 1). Sustituye a lo dicho en §1
(«Observación») y §2 sobre el resultado de una cita de bloque.

### 5.1 Hechos: `timezone('<zona>', x)` (producción, `sql_operation_facts_service.py`, +42/−6)

Comprobado en PostgreSQL (solo lectura, zonas de sesión UTC, America/Lima y Australia/Brisbane): para
`timestamp without time zone`, `timezone('UTC', x)` y `x AT TIME ZONE 'UTC'` dan el mismo tipo
(`timestamp with time zone`) y el mismo valor, distinto de la conversión implícita (que depende de la
sesión); para `timestamptz` ambas convierten en sentido contrario (naive), y los hechos solo listan columnas
naive. Todas las variantes de `pg_catalog.timezone` son STRICT; `timezone(x)` de un argumento usa la zona de la
sesión.

- `naive_timestamp_references`: nuevos `zone_applied` y `zone_form` (`AT TIME ZONE`, `timezone()` o null);
  `followed_by_at_time_zone` conserva su significado literal. Se acredita `timezone()` solo si la referencia es
  el segundo y último argumento completo de `timezone` (sin cualificar o de `pg_catalog`). No se acredita:
  `timezone(x)`, la columna como argumento de zona, la columna dentro de otra expresión, más de dos argumentos
  ni `otro.timezone(…)`.
- `null_propagation`: `timezone('<literal>', x)` entra en el subconjunto estricto, como `x AT TIME ZONE '<literal>'`;
  zona no literal, otro esquema o un argumento → sin acreditar (`unknown`).
- `postgresql_rule` y el prompt del revisor documental describen la equivalencia (`zone_applied`).
- Resultado: SQL 04 da ahora los mismos hechos que SQL 01 salvo la forma (`timezone()`), y `null_propagation`
  verificado; SQL 06 sigue sin zona aplicada.

### 5.2 `decide`: exclusión de más acreditada frente a contradicción o falta de evidencia

La versión de §2 rechazaba el SQL cuando ninguna cita precisa explicaba la exclusión, aunque estuviera dentro
de código acreditado para otra cosa: eso tomaba la falta de una cita como prueba. Ahora (con la exclusión ya
con código resoluble y caso excluido):

1. coincide exactamente con código del usuario, del conjunto o de otras reglas → no concluyente (sin cambios);
2. **acreditada** → error del SQL, con su base en el mensaje: a) «acreditada por una negación vinculada sobre ese
   código»: cada lexema no explicado por citas precisas lo cita una negación vinculada (not_implemented con código
   resoluble y motivo) dentro de ese código; o b) «ninguna otra cita incluye ese código»;
3. dentro de una cita más amplia (usuario, conjunto u otras reglas) y sin esa negación → **no concluyente**
   («falta evidencia para atribuirla»). Una negación de otra parte o de un bloque más amplio no la acredita.

Nunca se acepta nada automáticamente. SQL 13 (respuesta real grabada): el revisor negó «Fecha de cierre en
casos abiertos» citando exactamente la línea de la exclusión → error del SQL, sin errores de la revisión (prueba).

| Control (`ReglasExclusionCitadaTests`, 9) | Resultado |
|---|---|
| exclusión en un WHERE amplio de otra regla, con negación vinculada de ese código | rechazo (acreditada) |
| la misma sin negación, o dentro de una cita amplia del usuario | no concluyente |
| negación de otra parte o de un bloque más amplio | no concluyente |
| exclusión que ninguna otra cita incluye | rechazo |
| coincidencia exacta con otra regla | no concluyente (contradicción) |
| filtro legítimo del usuario (exacto o con `WHERE`) | no concluyente, sin rechazo |
| restricción legítima del conjunto | no concluyente, sin rechazo |
| restricción legítima citada solo dentro de un bloque | no concluyente (antes: rechazo) |
| SQL 13 grabado | rechazo acreditado por la negación de b14 |

### 5.3 Pruebas

- `ReglasZonaTimezoneTests` (3): equivalencia 01/04 en todos los campos salvo la forma; formas acreditadas
  y 6 negativas; `null_propagation` solo con zona literal.
- `ReglasExclusionCitadaTests` (9) y las 5 de exhaustividad.
- `prueba_e2_offline.py` 17/17 (se actualizó la fijación de SQL 04: antes fijaba el hecho falso).
- Regresión completa (producción modificada): **1226 pruebas, 1189 aprobadas, 37 archivadas, 0 fallidas**.
- Mutantes de producción: **13/13** detectados (`mutantes_zona_exclusion_resultado_2.txt`); en la primera pasada
  sobrevivieron 2 (más de dos argumentos, zona no literal) por falta de un caso negativo, que se añadió.

## 6. Ronda 3: la rama «ninguna otra cita incluye ese código» y recongelación

Comprobación de la rama: exigía la lista exhaustiva de la página (la afirmación existe en las reglas
extraídas), código resoluble del candidato y caso excluido, pero **no** el motivo del revisor (solo se copiaba
al mensaje). Sin él, el único fundamento era la ausencia de otras citas, que no prueba nada.

Corrección (producción, `decide`; sin capas ni llamadas nuevas): sin negación vinculada que la respalde, una
exclusión de más sin motivo del revisor queda **no concluyente** («sin motivo del revisor ni negación vinculada
que la respalde»). Con motivo, es error del SQL y el mensaje lo declara como **juicio del revisor validado
estructuralmente, no prueba determinista** («ninguna otra cita incluye ese código, lo que no prueba por sí solo
el defecto»). Con negación vinculada del mismo código: «respaldada por una negación vinculada sobre ese
código»; también es un juicio del revisor (dos respuestas coherentes), no una prueba. SQL 13 se conserva por esa
negación (prueba con la respuesta grabada).

Pruebas: `ReglasExclusionCitadaTests` 10 (nuevas: con motivo → error del SQL con el mensaje de juicio; sin
motivo → no concluyente; negación vinculada sin motivo propio → error respaldado) + 5 de exhaustividad.
Regresión completa **1227 pruebas, 1190 aprobadas, 37 archivadas, 0 fallidas**; mutantes de la exclusión **6/6**
(`mutantes_ronda3_resultado.txt`); `prueba_e2_offline.py` 17/17.

Recongelación en `congelado_2/` (sin LLM; esquema leído por producción en solo lectura, igual a
`esquema_dominio_cobalto.json`): 39 peticiones con huellas distintas; reglas de 524330 y 98518 (33 en las rondas
1-2, 35 en la 3); `temporal_context` resuelto en todas; `grouping_identity` unknown solo en 07; SQL 04 con
`zone_form: timezone()`; ninguna marca de evaluación; código congelado = actual (99 ficheros). `congelado/` (de
la ejecución 1) se conserva sin cambios.
