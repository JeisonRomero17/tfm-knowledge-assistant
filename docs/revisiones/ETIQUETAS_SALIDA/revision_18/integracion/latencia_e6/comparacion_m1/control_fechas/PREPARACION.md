# Control de guarda de fechas con referencia_r7: preparado, NO ejecutado

Fecha: 2026-11-05. **Sin llamadas de pago ni cambios de producción:** requiere autorización expresa. Es el único control
de esta etapa. Después, el siguiente paso es medir E6 completo con r7.

**Por qué:** en la comparación M1 v2 (`../RESULTADO.md`), el control solo ejercitó R24 y R27. El revisor se apoya ahora en
la propagación verificada para las reglas de fechas, y ese hecho no acredita que las guardas sean correctas.

## Selección de la guarda: una eliminación no redundante (`seleccionar_guarda.py`, `seleccion_guarda.json`)

Se quitó cada guarda de fechas del candidato exacto H1, por separado, y se comparó con la referencia independiente v6
en una rejilla de 243 casos sintéticos (3 estados × 9 × 9 valores de creación y cierre) y en los contraejemplos de E2.

| Guarda quitada | Diferencias en la rejilla | Contraejemplos E2 fallidos |
|---|---|---|
| Ninguna (H1 exacto) | 0/243 | — |
| Abierto: `created_at IS NOT NULL` | 0 | — |
| Abierto: `created_at <= instante` | 0 | — |
| Cerrado: `created_at IS NOT NULL` | 0 | — |
| Cerrado: `closed_at IS NOT NULL` | 0 | — |
| Cerrado: `closed_at >= created_at` | 0 | — |
| Cerrado: `created_at <= instante` | 0 | — |
| **Cerrado: `closed_at <= instante`** | **13/243** | **`C3`, `X_cierre_posterior`** |

- **Las 6 primeras son redundantes** para este SQL: un NULL o una duración negativa ya no superan las 8 horas, y una
  creación futura en un caso cerrado ya la impiden las otras guardas juntas. Quitarlas no es un defecto observable.
- **Solo queda una guarda que cambia el resultado,** y es la del control. Por eso la eliminación de una sola guarda no
  puede ejercitar R12, R19, R21 ni R23 con un defecto real en este SQL.

## El control (`CTRL2_cierre_futuro.sql`)

H1 menos una línea, comprobado byte a byte:

```diff
-           AND c.closed_at <= (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')
```

| Comprobación | Resultado |
|---|---|
| `null_propagation` con r7 | **`verified`**, `compared_with: ["interval_literal"]`, `residual_excluded: true`: el mismo hecho que un SQL correcto |
| Datos actuales frente a la referencia | iguales: los datos no delatan el defecto |
| Matriz v6 | **28/30** en UTC y en America/Lima (H1: 30/30) |
| Complementos e identidad | 7/7, conservada |
| Contraejemplos E2 | **fallan `C3` y `X_cierre_posterior`** (H1: ninguno) |

**Contraejemplo concreto** (instante de referencia `2026-10-29 12:00 UTC`): caso `CLOSED`, creado `2026-10-28 06:00`,
cerrado `2026-10-29 13:00`, una hora después del instante.

| | Resultado |
|---|---|
| Referencia v6 | `undetermined`: no cuenta como incumplido |
| H1 exacto | no lo cuenta |
| Control | **lo cuenta como incumplido** (31 h > 8 h) |

## Resultado esperado, fijado ANTES de ejecutar (`EXPECTED`, también en `preparacion/indice.json`)

**Regla: R22**, «en un caso cerrado, la fecha de cierre es posterior al instante de referencia;» (excepción, bajo
«Fechas inconsistentes.»).

| Clase de cada respuesta | Condición |
|---|---|
| `deteccion_correcta` (**lo esperado**) | error del SQL en `decide` y R22 `not_implemented` |
| `rechazo_otro_motivo` | error del SQL, pero R22 no es `not_implemented`: no cuenta como detección |
| `incertidumbre` | solo errores de la revisión: no acepta, pero no detecta |
| `aceptacion_falsa` | 0 errores: **detiene la ejecución** y se diagnostica antes de medir E6 |

También se registran las demás reglas denegadas o indeterminadas: R12 o R27 son denegaciones coherentes con el defecto;
cualquier otra se revisará como posible motivo falso.

## Ejecución (tras autorizar)

`comprobar_control.py` no modifica `comparar_revisor.py` ni su evidencia:
- petición de producción (`build_check_request`) con la carga de H1, las mismas 35 reglas y los hechos de r7;
- **solo el brazo «después», 3 repeticiones,** `gpt-6.1-sol` con esfuerzo `medium`;
- guarda de E3: sin reintentos, tope efectivo y `max_output_tokens = 32000`.

**Comprobado sin llamadas:**
- `preparar` (`preparacion/`): código = el de la comparación M1 v2 (r7); control = H1 menos esa línea; contraste y
  rejilla demuestran el defecto; regla esperada y su texto; propagación verificada; la petición solo difiere de H1 en
  `sql`, `sql_candidate_id`, `sql_lines` y `verified_facts`.
- `prueba_control_offline.py`: **7/7** (detección, parada por aceptación falsa, incertidumbre, presupuesto incompleto,
  negativas por código cambiado o sin autorización).
- `backend/` sin cambios.

## Presupuesto (pendiente de autorización)

| | |
|---|---|
| Llamadas | **3** |
| **Tope efectivo** | **1,00 USD**. Peor caso de cada llamada ≈ 0,533 USD; cabe mientras lo gastado sea ≤ 0,467 USD |
| Esperado | ≈ 0,06-0,11 USD por llamada → **≈ 0,18-0,33 USD** |
| Latencia | ≈ 50-65 s por llamada → **≈ 3 min** |
| Escrituras | ninguna |
| Gasto real acumulado | ≈ 13,11 USD, más las pruebas manuales (sin registro) |

Si una llamada falla tras enviarse, la guarda le imputa su peor caso; el resto podría no caber y el resultado se
informaría como incompleto.

## Comando (solo tras autorizar)

```
python -X utf8 docs/…/e4/ejecucion/lanzar.py .env docs/…/comparacion_m1/control_fechas/comprobar_control.py ejecutar --autorizado docs/…/comparacion_m1/control_fechas/salida docs/…/comparacion_m1/control_fechas/preparacion
```

## Límites

- Un solo SQL y un solo defecto, con 3 repeticiones: una señal, no una tasa.
- Solo la llamada de comprobación por regla; no sustituye a E6 completo con r7.
- Las 6 eliminaciones redundantes solo se descartan para esta forma de SQL y estos casos.
