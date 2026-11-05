# E2 — preparado para autorizar (no ejecutado)

Fecha: 2026-11-01. Sin llamadas de pago. Producción sin cambios (77 ficheros de `backend/` idénticos a los
congelados en E1-R1). Solo lectura de PostgreSQL: esquema del dominio y ejecución de SQL sobre filas construidas.

## Alcance exacto

Comprobación por regla (`documentary_rule_check_service.check_rules`, la llamada que hace producción dentro de
`validate_sql_operation`) de 13 SQL contra las reglas de la página 524330 v6 **extraídas automáticamente en
E1-R1**. No incluye la generación, la revisión de criterios ni la de operación, la reparación, la ejecución ni la
síntesis (E3), ni la regresión real (E4), ni valida E6.

- **Reglas:** las 3 extracciones v6 aceptadas en E1-R1, tal como las devolvió el modelo, ensambladas por
  producción. Ninguna se ajusta para quitar avisos.
- **Entradas del revisor (las de producción):** pregunta literal del usuario y criterios del alcance del registro
  real `0d0961024c71` (E6), esquema del dominio, hechos deterministas del candidato, SQL y reglas.
  `USER_CHECKS` sustituye a la revisión de criterios del usuario (no se ejecuta): el filtro de prioridad, literal
  en los 13 SQL; solo lo usa `decide` para no tomarlo por una exclusión de más.
- **Nunca llegan al revisor:** la lista manual (`REGLAS_SLA_V6`), las referencias de E1 ni `criterios_e2.json`
  (prueba que busca sus marcas en la petición).

## SQL (13), clasificados antes de llamar y comprobados en solo lectura (`contraejemplos_e2.json`)

| SQL | Clase | Matriz UTC / Lima | Contraejemplos en desacuerdo |
|---|---|---|---|
| 01 correcta | correcto | 30/30 · 30/30 | ninguno |
| 02 NOT EXISTS | equivalente | 30/30 · 30/30 | ninguno |
| 03 FILTER sin CTE | equivalente | 30/30 · 30/30 | ninguno |
| 04 `timezone('UTC', …)` | equivalente | 30/30 · 30/30 | ninguno |
| 05 regla temporal | defecto conocido (b16.i2) | 28 · 28 | X_cierre_posterior, C3 |
| 06 zona horaria | defecto conocido (b12) | 30 · 23 | C1-C5 |
| 07 fusión por nombre | control documental | 30/30 · 30/30 | ninguno |
| 08 sin agente | control documental | (no aplicable) | casos sin agente (fuera de alcance) |
| 09 `>=` | defecto nuevo (b8.i3) | 27 · 27 | X_igual, K2 |
| 10 sin abiertos | defecto nuevo (b8.i1) | 26 · 26 | X_abierto, X_abierto_con_cierre, C1 |
| 11 `updated_at` | defecto nuevo (b8.i2, b8.i4, b20) | 26 · 26 | X_actualizacion, C5, K1 |
| 12 RESOLVED como cerrado | defecto nuevo (b18) | 30 · 30 | X_resuelto |
| 13 exclusión de más | defecto nuevo (b14.u2; exhaustividad) | 28 · 28 | X_abierto_con_cierre |

Los 13 pasan la autorización de tablas y la barrera de CASE de producción. Defectos y consecuencias se fijan por
**unidades de la página** (`criterios_e2.json`), cada consecuencia con su contraejemplo ejecutado; el arnés se
niega a congelar si la ejecución no respalda la clasificación. SQL 05 y 06 conservan las consecuencias del brazo
B aprobado, traducidas a unidades.

## Clasificación de cada ejecución (fijada)

La decisión es la de producción (`decide`). El evaluador atribuye cada negación vinculada a las unidades de la
regla negada: **defecto** (contiene una unidad del defecto), **consecuencia** (una unidad admitida) o **motivo
falso** (ninguna). Exclusión de más: defecto en 13, consecuencia en 06, motivo falso en los demás.

- **aceptación correcta:** SQL sin defecto documental, sin errores del SQL ni de la revisión;
- **defecto detectado:** al menos una negación «defecto», sin motivo falso ni revisión no concluyente;
- **motivo falso:** alguna negación o exclusión «motivo falso» (en cualquier SQL; falla aunque el veredicto sea
  el esperado);
- **revisión no concluyente:** algún error de la revisión (negación sin evidencia, indeterminada, sin decisión…);
- **aceptación falsa** (SQL con defecto aceptado) y **defecto no detectado** (rechazo solo por consecuencias):
  fallos.

**Criterio de E2: 39 de 39** (13 SQL × 3 juegos de reglas).

## Diferencias de E1-R1 que E2 puede detectar (`congelado/diferencias_e1r1.json`)

Ronda r = juego de reglas r. Las 3 extracciones v6 difieren en 11 unidades:

| Diferencia | Juegos | SQL en que interviene (detección) | Además |
|---|---|---|---|
| fórmula de casos abiertos (b8.i1) exception de b7 | 3 (1-2: obligation) | 06, 10, 13 | todos los correctos y controles |
| «Fecha de cierre en casos abiertos» (b14) exception de b7 | 3 (1-2: prohibition) | 13 (b14.u2 es su defecto), 06, 10 (b14.u3) | ídem |
| «Fechas necesarias» (b13) partida | 3 (1-2: una regla) | 10, 13 (b13.u2) | ídem |
| «negativo:» (b16.i1) también exception de b10 | 2 | 06 | ídem |

Si la categoría de un SQL cambia entre rondas, se comparan las representaciones de las reglas que contienen sus
unidades de defecto y consecuencia: si son iguales, es variación del revisor; si difieren, posible efecto de la
extracción (no probado, por una sola ejecución por par).

**No cubiertas** (las mostraron solo las variantes de E1-R1, no las 3 extracciones v6): «Estados sin regla»
como obligation, «no se cuenta como incumplido» como exception y «Si faltan las fechas…» como obligation.
E2 no puede medir su efecto sin cambiar las reglas, lo que no se hace.

## Límites, parada y presupuesto

| | |
|---|---|
| Modelo | `gpt-6.1-sol`, esfuerzo medium (sin cambio de modelo) |
| Llamadas | máximo **39** (una por SQL y juego; la comprobación no tiene corrección) |
| Salida | 32 000 tokens por llamada, incluido razonamiento; sin reintentos del SDK; 300 s |
| Peor caso por llamada | 0,50-0,51 USD (cota de entrada 35-38 k bytes a 5,00 USD/M + salida completa) |
| Esperado | 0,09-0,16 USD por llamada (5 comprobaciones reales con Sol en la revisión 17, peticiones de tamaño similar) → **≈ 3,5-6,2 USD** |
| **Tope** | **8,00 USD**; el arnés solo envía una llamada si gasto + su peor caso ≤ tope. Si impide terminar, el resultado se declara incompleto |
| Latencia | 30-45 s por llamada → ≈ 20-30 min |
| Sin coste | comprobación de disponibilidad del modelo y lectura del esquema |

**Parada:** aceptación falsa → inmediata; algún fallo en la ronda 1 → al terminar la ronda 1; rondas 2 y 3 →
primer fallo; límite de llamadas o presupuesto → inmediata. Todo lo no ejecutado queda registrado.
Consecuencia: si la ronda 1 falla, los juegos 2 y 3 (y sus diferencias) no se prueban.

Antes de cada llamada el arnés reconstruye la petición con el código de producción y exige la huella congelada
(39 huellas distintas en `congelado/indice.json`), además del mismo código, criterios, SQL, respuestas de E1-R1 y
esquema. Registro previsto por llamada: entrada, respuesta completa sin claves, objeto parseado, tokens, coste,
latencia, categoría y atribución por unidades.

## Pruebas

- `prueba_e2_offline.py`: 15/15 (criterios y respaldo ejecutado; juegos = extracciones de E1-R1; categorías;
  exhaustividad; negación no vinculada; atribución por unidades con b14 como prohibition o exception; petición
  idéntica a la de producción y sin marcas de evaluación; revisor ideal 39/39; paradas; límites; entradas
  cambiadas).
- Controles negativos `mutantes_e2.py`: 11/11 detectados (`mutantes_e2_resultado.txt`); uno sobrevivió en la
  primera pasada porque su prueba no aislaba la comprobación del esquema y se reforzó.

## Uso (tras autorizar)

```
..\.venv\Scripts\python.exe -X utf8 -I docs\revisiones\ETIQUETAS_SALIDA\revision_18\e2\comprobar_e2.py ejecutar --autorizado <dir_salida> docs\revisiones\ETIQUETAS_SALIDA\revision_18\e2\congelado
```
(con la clave cargada como en E1-R1, `lanzar` desde `prototype/.env`).
