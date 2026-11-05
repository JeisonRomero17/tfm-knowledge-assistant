# Comparación acotada del revisor antes y después de M1: preparada, NO ejecutada

Fecha: 2026-11-05. **Sin llamadas de pago:** requiere autorización expresa.

## Qué compara

- **Candidatos:** los mismos SQL grabados, el 1.er candidato `(CASE … ELSE NULL END) > INTERVAL '8 hours'` de **H1**
  (validación HTTP, r5) y de **V2** (`v1v2_b`, r4). Los dos tuvieron la comprobación por regla no concluyente
  (`review_errors: 7`, `sql_errors: 0`).
- **Brazos,** con la petición de producción (`documentary_rule_check_service.build_check_request`, las 35 reglas de
  la caché, misma pregunta, criterios, esquema y SQL numerado):

| Brazo | `verified_facts` |
|---|---|
| **antes** | Tal como los recibió el revisor (`null_propagation: unknown`) |
| **después** | Recalculados con r7 (`null_propagation: verified`, `compared_with: ["interval_literal"]`, `residual_excluded: true`) |

## Comprobado gratis (`preparar`, `preparacion/`)

- **«Antes» reconstruido = la petición grabada, byte a byte,** para H1 y V2. En H1, también el esquema de salida
  enviado.
- **«Después» solo cambia** `verified_facts.filter_contexts` (el resto de claves de la carga y el prompt de sistema
  son iguales).
- **Huellas:** las de cada petición y el código (`sql_operation_facts_service`, `documentary_rule_check_service`,
  `sql_semantic_validator_service`, `documentary_rule_service` y `llm_config`) quedan fijadas en
  `preparacion/indice.json`; `ejecutar` se niega si algo cambió.
- **Offline:** `prueba_comparar_revisor_offline.py`, 6/6:
  - reconstrucción y huellas;
  - orden intercalado;
  - 12 llamadas;
  - agregación por brazo;
  - parada por el tope de la guarda;
  - negativa si cambió el código o falta la autorización.

## Ejecución (tras autorizar)

- **Envíos:** cada petición **3 veces**, intercalando: H1/antes, H1/después, V2/antes, V2/después, y así otras dos
  rondas. **12 llamadas** a `gpt-6.1-sol` con esfuerzo `medium` (`DOCUMENTARY_CHECK_*`).
- **Guarda de E3** (en proceso):
  - tope efectivo y sin reintentos;
  - fija `max_output_tokens = 32000` igual en los dos brazos (las respuestas grabadas usan ≈ 5.500).
- **Decisión de cada respuesta:** con la función de producción `decide` (errores del SQL y de la revisión), usando
  los fragmentos cubiertos de la revisión de criterios grabada.
- **Se mide por brazo:**
  - nº de comprobaciones concluyentes (`review_errors = 0`) y de rechazos del SQL;
  - distribución de estados;
  - segundos y tokens de salida.

**Criterio de lectura:**
- **Señal favorable a M1:** «antes» repite el no concluyente y «después» es concluyente sin rechazar el SQL.
- **Con 3 repeticiones por brazo** la tasa es orientativa. No sustituye a A1, la ejecución real completa de E6
  con r7.

## Presupuesto (pendiente de autorización)

| | |
|---|---|
| Llamadas | **12** (máximo de la guarda) |
| Tope efectivo | **2,50 USD**. Peor caso de cada llamada con la guarda: ≈ 0,534 USD; cabe mientras lo gastado sea ≤ 1,97 USD |
| Esperado | ≈ 0,09-0,12 USD por llamada (las grabadas: 0,094-0,107) → **≈ 1,1-1,4 USD** |
| Latencia | ≈ 50-60 s por llamada → **≈ 10-12 min** |
| Escrituras | ninguna en la base (solo lectura de la caché de reglas en `preparar`) |
| Gasto real acumulado | ≈ 11,59 USD, más las pruebas manuales (sin registro) |

## Comando (solo tras autorizar)

```
python -X utf8 docs/…/e4/ejecucion/lanzar.py .env docs/…/integracion/latencia_e6/comparacion_m1/comparar_revisor.py ejecutar --autorizado docs/…/integracion/latencia_e6/comparacion_m1/salida docs/…/integracion/latencia_e6/comparacion_m1/preparacion
```

**Si falla:** se conserva la evidencia y se diagnostica antes de corregir o repetir.
