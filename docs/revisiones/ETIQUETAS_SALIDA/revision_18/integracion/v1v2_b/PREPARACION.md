# Continuación V1 → V2 con caché parcial (opción b): preparada, NO ejecutada

Fecha: 2026-11-05. Rama `integracion/revision-18` en `prototype`, sin commit. **Sin llamadas de pago.** La recarga de
créditos no autoriza esta ejecución: requiere autorización expresa.

## 1. Qué cambia y qué no

- **Producción: sin cambios.** El backend es idéntico byte a byte a `../referencia_r4` (77 ficheros).
- **Las 2 filas de reglas se conservan.** No se borra nada, y el arnés no tiene ninguna ruta de borrado.
- **Criterios de exactitud de E6: los mismos** (los de E3a, contra la referencia independiente v6).
- **Los otros siete casos no se repiten.**

**Arnés** (`ARNES.diff`):
- `validar_integrado.py`, dos ganchos:
  - la parada previa sobre la caché pasa a ser la función `rules_precheck` (por defecto, la misma: caché vacía);
  - `run_turn` envuelve, **solo para observar**, `sql_semantic_validator_service.rules_for_structure`, que es el
    único punto de llamada de producción (lo comprueba una prueba). Por cada página solicitada registra la clave
    completa y si ya estaba en la caché antes de la llamada (`reglas_solicitadas.json`).
- `continuar_v1v2.py` (nuevo): reutiliza `repetir_v1v2.py` (V1 y V2; 2,00 USD, 40 llamadas por turno, 80 en total)
  y sustituye la parada previa, el estado leído y los criterios de caché.

## 2. Comprobación de vigencia de las reglas guardadas (solo lectura, hecha)

| Fila | Reglas | md5 | Estructura: misma versión y hash | Contrato vigente | Modelo `gpt-6.1-sol` |
|---|---|---|---|---|---|
| 524322 v2 | 7 | `70248f1d…` | sí | sí (`8f00980900957821…`) | sí |
| 524330 v6 | 33 | `2334fa27…` | sí | sí | sí |

**Parada previa del arnés,** gratuita y antes de cualquier llamada:
- la congelación registra las filas completas (`rules_at_freeze`: página, versión, `storage_sha256`,
  `contract_sha256`, modelo y md5);
- al ejecutar, las filas deben ser **exactamente** las congeladas;
- cada fila debe seguir vigente: la estructura guardada de su página tiene la misma versión y el mismo hash, el
  contrato es el vigente y el modelo es el de extracción configurado;
- si algo no se cumple, el arnés se detiene sin llamar ni borrar;
- se mantienen las demás paradas previas: backend = `referencia_r4`, 36 estructuras, Confluence en sus versiones,
  referencias iguales y salida vacía.

## 3. Criterios

**V1 (E6):**
- **todos los criterios de exactitud de E6:** sin error, `success`, SQL ejecutado, contraste v6 (matriz 30/30 en
  UTC y America/Lima, 15 contraejemplos, complementos 7/7, identidad), respuesta publicada con cada fila y
  comprobación documental aceptada;
- se retira `reglas_extraidas_automaticamente`, porque con caché parcial puede no haber nada que extraer;
- se sustituye por la caché parcial:
  - `reglas_solicitadas_por_la_comprobacion`: hubo peticiones de reglas, sin excepción;
  - `reglas_vigentes_para_cada_pagina_solicitada`: cada página solicitada tiene después su fila con el contrato
    vigente y el modelo configurado;
  - `reglas_existentes_sin_cambios`: las filas previas siguen con el mismo md5;
  - `reutilizadas_desde_la_cache`: cada página con fila previa se encontró en la caché;
  - `extraidas_solo_las_paginas_que_faltaban`: las páginas del log `[DOCUMENTARY RULE EXTRACTION]` coinciden
    exactamente con las solicitadas que no estaban guardadas y con las filas nuevas. Hay llamadas `RuleExtraction`
    si y solo si faltaba alguna, y todas usan `gpt-6.1-sol`;
  - `cada_pagina_extraida_una_vez`: un único primer intento por página que faltaba;
  - `comprobacion_por_regla_con_reglas_guardadas`: hubo `DocumentaryRuleReview`.

**V2 (E6, otra conversación), solo si V1 pasa todos los criterios:**
- los mismos criterios;
- además, `reutilizacion_completa_sin_extraccion`:
  - todas las páginas solicitadas estaban en la caché antes de la llamada;
  - 0 llamadas `RuleExtraction` y 0 líneas de extracción;
  - las filas son idénticas antes y después.

**Riesgo aceptado:** la recuperación varía entre ejecuciones (524322 frente a 295216). Si V2 recupera una página que
V1 no pidió, la extraerá y **V2 fallará** la reutilización completa. Es el comportamiento exigido; no se relaja.

## 4. Verificación sin llamadas de pago

- `../prueba_validar_integrado_offline.py`: **23/23**, las 13 anteriores más 10 nuevas
  (`ContinuacionCachePartialTests`):
  - turnos, límites y referencia;
  - V1 mixta: extrae solo 98518 y V2 lo reutiliza todo;
  - todo en caché: no extrae y pasa;
  - reextraer una página guardada: falla V1 y omite V2;
  - V2 que necesita una página nueva: falla;
  - V2 solo si V1 pasa la exactitud;
  - fila no vigente por contrato, modelo, hash o versión: se detiene sin llamar ni borrar;
  - filas cambiadas desde la congelación: se detiene;
  - el envoltorio cubre el único punto de llamada de producción;
  - sin autorización, se niega.
- **Mutantes del arnés, uno a uno** (y el original restaurado):
  - M1 (parada previa sin vigencia): matado, 4 fallos;
  - M2 (filas existentes siempre sin cambios): matado;
  - M3b (sin el criterio de reutilización completa): matado;
  - M3 (quitar dos conjunciones de ese criterio): **sobrevive**, porque son redundantes con
    «0 `RuleExtraction`, 0 líneas y filas idénticas», que lo detectan igualmente.
- **Regresión de producción:** no se repitió. El backend es idéntico a `referencia_r4`, validada con
  1277 / 1240 / 37 / 0.

## 5. Presupuesto actualizado (pendiente de autorización)

| | |
|---|---|
| Turnos | V1 y, solo si pasa todo, V2. Una vez cada uno, sin reintentos (SDK `max_retries=0`) |
| Llamadas máximas | 40 por turno, 80 en total |
| **Tope efectivo** | **2,00 USD**, con la guarda sobre todas las `responses.parse`: lo gastado más el peor caso de cada llamada frente a lo restante |
| Extracciones previstas | V1: solo las páginas que falten (≈ 0,03 USD por página; 98518 si se recupera como la última vez); V2: 0 |
| **Esperado** | **V1 ≈ 0,35-0,55 USD; V2 ≈ 0,30-0,50 USD; total ≈ 0,65-1,05 USD** |
| Referencias de coste | E3a: 17 llamadas, 0,47 USD; V1 interrumpido: 9 completadas, 0,17 USD real |
| Gasto real acumulado | ≈ **10,22 USD**; con el tope, como máximo ≈ 12,22 USD |
| Latencia | ≈ 3-8 min por turno, más ≈ 1 min de carga de BGE-M3 |

La guarda imputa a su peor caso las llamadas que fallan tras enviarse (p. ej. un 429). Es contabilidad
conservadora, no gasto real.

**Escrituras previstas en la base activa,** en el flujo normal y sin borrar nada:
- filas nuevas en `documentary_rules` solo para las páginas que falten;
- 1-2 filas en `conversation_turns`.

Datos de negocio y Confluence: solo lectura.

## 6. Uso (solo tras autorizar)

Desde `prototype/`, con el lanzador que carga `.env` sin mostrarlo. La congelación solo lee (PostgreSQL, Monday y
la caché de reglas):

```
python -X utf8 docs/…/e4/ejecucion/lanzar.py .env docs/…/integracion/continuar_v1v2.py congelar --autorizado docs/…/integracion/v1v2_b/congelado
python -X utf8 docs/…/e4/ejecucion/lanzar.py .env docs/…/integracion/continuar_v1v2.py ejecutar --autorizado docs/…/integracion/v1v2_b/salida docs/…/integracion/v1v2_b/congelado
```

**Si falla:** se conserva la evidencia y se diagnostica antes de corregir o repetir.
