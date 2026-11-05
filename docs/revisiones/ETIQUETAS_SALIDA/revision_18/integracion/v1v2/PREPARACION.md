# Repetición única V1 → V2 (E6, persistencia de reglas) — preparada para autorizar (no ejecutada)

Fecha: 2026-11-05. Rama `integracion/revision-18` en `prototype`, sin commit. Sin llamadas.

## 1. Nueva referencia de código: `../referencia_r4/indice.json`

- Contiene la huella de los 83 ficheros de código (todo `backend/app` más los arneses y herramientas de contraste),
  las 36 páginas y los modelos de `congelado_r3`.
- **Diferencia del backend respecto a `congelado_r3`:** solo `backend/app/services/analysis_state_service.py`.
- Su diff (49 líneas de cambio) es **idéntico** al documentado en `../poblacion_unica/CAMBIOS.diff`, y su base
  coincide por sha256 con `congelado_r3`.
- **Cambios fuera de producción desde la validación anterior:**
  - `verificar_reglas_automaticas.py`: `ReglasPoblacionUnicaPasoTests` y el ajuste justificado de una prueba;
  - `mutantes18.py`: 4 mutantes;
  - el arnés (abajo) y la documentación.
- **Se conservan** los criterios y los resultados anteriores: `../ejecucion/RESULTADO.md`, `congelado_r3` y las
  ejecuciones de E3 y E4.

## 2. Arnés

`repetir_v1v2.py` reutiliza `validar_integrado.py` con solo los turnos V1 y V2 y sus límites.

**Cambios del arnés** (`ARNES.diff`, no de producción):
- la referencia pasa a `referencia_r4`, y el arnés se niega a ejecutarse si el backend no es idéntico a ella;
- **V2 solo si V1 pasa.** Se retira la excepción anterior, que permitía V2 si V1 había guardado reglas;
- criterios añadidos para distinguir extracción de reutilización (§4).

**Pruebas sin red:** `../prueba_validar_integrado_offline.py`, 13/13. Las nuevas cubren:
- solo dos turnos, límites y referencia r4;
- extracción seguida de reutilización;
- V2 omitido si V1 no pasa aunque haya guardado reglas;
- reglas reescritas con la misma clave, que no cuentan como reutilización;
- autorización.

**Regresión:** 1277 / 1240 / 37 / 0.

## 3. Estado previo comprobado (solo lectura; no se borra nada)

`estado_previo.txt`, base activa 127.0.0.1:5433/`tfm_prototype`:
- `documentary_rules`: **0 filas**. V1 ejercitará la extracción. El arnés se niega a ejecutarse si hay reglas
  guardadas, en lugar de borrarlas;
- `confluence_page_structure`: 36, incluidas las páginas de la evidencia de E6: 295216 v2, 524330 v6 y 98518 v3;
- `conversation_turns`: 382; `monday_pending_queries`: 42.

## 4. Criterios

**V1: E6 completo** (todos los de E3a) **más la persistencia**:
- `sin_error`, `estado_success`, `sin_paso_fallido`, `sin_error_parcial` y `sql_ejecutado`;
- **contraste con la referencia independiente v6** (solo lectura): datos actuales iguales, matriz 30/30 en UTC y en
  America/Lima, los 15 contraejemplos de E2, complementos 7/7 e identidad conservada en las dos zonas;
- `respuesta_contiene_cada_fila`: la respuesta **publicada**;
- `comprobacion_documental_aceptada`: la última comprobación por regla, sin errores;
- `reglas_extraidas_automaticamente` y **`reglas_extraidas_y_guardadas`**: hubo llamadas `RuleExtraction` y filas
  nuevas en `documentary_rules`;
- **`paginas_extraidas_iguales_a_guardadas`**: las páginas registradas en `[DOCUMENTARY RULE EXTRACTION]` son
  exactamente las de las filas nuevas, y todas con `model = gpt-6.1-sol`.

**V2: solo si V1 pasa.** Los mismos criterios de E6 (sin el de extracción) **más la reutilización**:
- **`reglas_desde_cache_sin_extraccion`**: ninguna llamada `RuleExtraction` y ninguna página nueva;
- **`reglas_guardadas_sin_cambios`**: ninguna línea `[DOCUMENTARY RULE EXTRACTION]`, y las filas de
  `documentary_rules` idénticas antes y después (`page_id`, `version`, `model` y `md5(rules)`);
- **`comprobacion_por_regla_con_reglas_guardadas`**: hubo `DocumentaryRuleReview`, es decir, las reglas recuperadas
  se usaron.

**Cómo se distingue extracción de reutilización:**

| Señal | Extracción (V1) | Reutilización (V2) |
|---|---|---|
| Llamadas `RuleExtraction` (guarda) | ≥ 1 por página nueva | 0 |
| Log `[DOCUMENTARY RULE EXTRACTION]` | una por página | ninguna |
| Filas de `documentary_rules` | aparecen filas nuevas | mismas filas y misma huella `md5(rules)` |
| `DocumentaryRuleReview` | sí | sí |

Una reextracción que reescribiera la misma clave (`ON CONFLICT … DO UPDATE`) cambiaría la huella o dejaría su
línea de log y su llamada, así que no pasaría por reutilización.

**Diagnóstico, no criterio:** la vía SQL, la reparación, las correcciones de síntesis y las ramas nuevas.
Concretamente, que el intérprete devuelva un único ámbito o reciba `SINGLE_POPULATION_ERROR`.

## 5. Presupuesto y límites efectivos

| | |
|---|---|
| Turnos | **V1** y, solo si pasa, **V2**. Una vez cada uno, sin reintentos |
| Llamadas máximas | **40 por turno, 80 en total** |
| **Tope efectivo** | **2,00 USD**. La guarda envuelve todas las `responses.parse` del proceso; antes de cada llamada compara lo gastado más el peor caso de esa llamada con lo restante. Un límite detiene el turno y el siguiente |
| Peor caso por llamada | Sol ≈ 0,37-0,58; mini ≈ 0,58-0,61 |
| Coste de referencia | E3a (2.ª E3): 17 llamadas, 0,47 USD, con extracción de 3 páginas ≈ 0,09 y reparación; V1 fallido del 05-11: 5 llamadas, 0,068 |
| **Esperado** | **V1 ≈ 0,45-0,60 USD; V2 ≈ 0,35-0,50 USD; total ≈ 0,8-1,1 USD** |
| Latencia | ≈ 3-8 min por turno (más ≈ 1 min de carga de BGE-M3) |

Gasto real acumulado: **10,05 USD**. Con el tope, como máximo 12,05.

**Escrituras previstas en la base activa** (flujo normal; no se borra nada):
- filas en `documentary_rules` para las páginas extraídas (3 en E3a);
- 1-2 filas en `conversation_turns`.

Datos de negocio y Confluence: solo lectura.

**Paradas previas** (gratuitas), antes de cualquier llamada:
- el backend no es idéntico a `referencia_r4`;
- faltan tablas o estructuras;
- hay reglas ya guardadas;
- Confluence está en otra versión;
- las referencias SQL, Monday o E3b difieren de las congeladas;
- la salida ya tiene contenido.

**Si falla:** se conserva la evidencia y se diagnostica antes de corregir o repetir.

## 6. Uso (tras autorizar)

Desde `prototype/`, con el lanzador que carga `.env` sin mostrarlo:

```
python -X utf8 docs/…/e4/ejecucion/lanzar.py .env docs/…/integracion/repetir_v1v2.py congelar --autorizado docs/…/integracion/v1v2/congelado
python -X utf8 docs/…/e4/ejecucion/lanzar.py .env docs/…/integracion/repetir_v1v2.py ejecutar --autorizado docs/…/integracion/v1v2/salida docs/…/integracion/v1v2/congelado
```

La congelación solo lee: las referencias de PostgreSQL y el tablero de Monday.
