# E3 — preparado para autorizar (no ejecutado)

Fecha: 2026-11-01. Sin llamadas de pago. Código actual de prototype_r18, sin cambios de producción (83 ficheros
congelados). E2 se conserva con 38/39 y su limitación documentada (`e2/continuacion/RESULTADO.md`).

## 1. Comprobación previa offline: defecto del SQL más revisión no concluyente

`reproducir_rechazo_13.py` → `reproduccion_rechazo_13.json`. Recorrido real de producción (`SQLService.ask` →
`validate_sql_semantics` → revisión de criterios → `validate_sql_operation` → revisión de operación →
`check_rules` con la **respuesta real grabada** de E2 ronda 3 / SQL 13 → `decide`), con la ejecución SQL
bloqueada y la reparación interceptada:

- la petición de comprobación es idéntica a la de `congelado_2` (huella);
- el SQL **se rechaza** (no se ejecuta) y se hace **exactamente una** reparación;
- la reparación recibe, en un único mensaje: el defecto del SQL («Condición documental no implementada … Fecha de
  cierre en casos abiertos…», con el motivo del revisor) y, por separado, «**Revisión no concluyente** (estos
  motivos no acreditan por sí solos un defecto del SQL; no cambies código correcto para atenderlos)» con la
  exhaustividad sin acreditar; también el SQL fallido, la pregunta con sus criterios y `requires_full_sql`;
- si la reparación no devuelve nada, el paso termina con «No hay una consulta SQL respondible para ejecutar».

## 2. Alcance de E3

**E3a** — la pregunta E6, **una vez**, por `OrchestratorService.ask`: catálogo (Confluence y Monday en lectura),
contexto, planificación, estado de análisis, RAG, generación SQL, revisión de criterios, revisión de operación,
**extracción automática** de reglas de las páginas de la evidencia (sin reglas preparadas ni lista manual: el
almacén solo tiene la estructura de las 36 páginas sincronizadas), comprobación por regla, la única reparación si
corresponde, ejecución de solo lectura y síntesis.

**E3b** — «¿Cuántos casos de prioridad HIGH hay en Cobalto por estado?», **una vez, solo si E3a pasa**: sin
criterios documentales; referencia fijada en la congelación (solo lectura): CLOSED 2, IN_PROGRESS 4, OPEN 4.

Aislamiento: el turno de conversación y cualquier consulta pendiente de Monday se capturan en memoria; reglas y
estructuras en un almacén en memoria con el contrato de producción; PostgreSQL y Confluence solo en lectura.
**No ejercita** la ingesta ni la persistencia de estructuras y reglas (sus tablas no existen en la base activa y no
se crean).

## 3. Criterios (fijados)

E3a pasa si se cumplen todos: sin error; estado `success`; ningún paso fallido ni error parcial; SQL ejecutado;
reglas extraídas automáticamente (al menos una página); la última comprobación documental sin errores del SQL ni
de la revisión; **contraste del SQL ejecutado con la referencia independiente v6**: datos actuales iguales,
matriz de 30 casos 30/30 en UTC y America/Lima (incluye los casos límite: igualdad exacta, microsegundos, instante
de referencia, cierre posterior, creación futura, estados sin regla, sin estado), los 15 contraejemplos de E2
(X_*, C1-C5, K1-K4), complementos 7/7 e identidad conservada en ambas zonas; la respuesta contiene cada fila (nombre
y número). Se registran aparte: si hubo reparación, el primer candidato y el error que recibió la reparación.

E3b pasa si: sin error; `success`; sin paso fallido; **ninguna llamada al modelo documental**; filas ejecutadas =
referencia; la respuesta contiene cada estado y su número.

## 4. Límites, parada y presupuesto

| | E3a | E3b |
|---|---|---|
| Ejecuciones | 1 | 1 (solo si E3a pasa) |
| Llamadas máximas (todas las `responses.parse`) | **40** | **15** |
| Modelos | gpt-5.4-mini (planificación, SQL, revisiones de criterios y operación, síntesis); gpt-6.1-sol medium (extracción y comprobación documentales) | gpt-5.4-mini |
| Salida | Sol: 32 000 tokens (fijado por el arnés); mini: sin límite de producción (peor caso 128 000) | ídem |
| Peor caso por llamada | mini ≈ 0,58-0,62 USD; Sol extracción ≈ 0,37-0,40; Sol comprobación ≈ 0,55 | mini ≈ 0,58-0,62 |
| Esperado | mini ≈ 12-20 llamadas, 0,10-0,30 USD; Sol: extracción de las páginas de la evidencia (≈ 3-5, cada una ≤ 2 llamadas, 0,01-0,06) y 1-2 comprobaciones (≈ 0,10) → **≈ 0,3-0,9 USD** | ≈ 8-12 llamadas → **≈ 0,05-0,2 USD** |
| **Tope** | **3,00 USD** | **1,00 USD** |
| Latencia | carga de BGE-M3 ≈ 1-2 min; ≈ 3-8 min | ≈ 1-3 min |

Total autorizable: **4,00 USD**, ≤ 55 llamadas. Sin coste: lectura de Confluence (36 páginas) y de Monday, y la base.

**Parada:** cada pregunta se ejecuta una sola vez, sin reintentos del SDK ni repeticiones; un límite de llamadas o
de presupuesto, o un error del proveedor, detiene esa pregunta (se registra lo hecho); E3b no se ejecuta si E3a no
pasa. Antes de empezar se exige el mismo código que en la congelación y que cada página de Confluence siga en su
versión. Ningún modelo sin tarifa fijada ni `responses.create` puede llamarse. Registro por llamada: entrada,
respuesta completa sin claves, objeto parseado, tokens, coste y latencia; más el log, la respuesta del
orquestador, el SQL ejecutado y el contraste.

## 5. Pruebas

`prueba_e3_offline.py` 8/8 (guarda con dos modelos, límites, presupuesto, `create` bloqueado, almacén con el contrato
de producción, congelación y versiones, aislamiento de escrituras, E3b condicionada, evaluación de E3b);
controles negativos 10/10 (`mutantes_e3_resultado.txt`). El recorrido completo con LLM no se puede simular sin
llamadas: lo cubre la reproducción del §1 para el caso de rechazo.

Uso (tras autorizar), con la clave de `prototype/.env` como en ejecuciones anteriores:
`comprobar_e3.py ejecutar --autorizado <dir_salida> …\e3\congelado`.
