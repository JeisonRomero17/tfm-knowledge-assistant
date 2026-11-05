# Comparación del revisor antes y después de M1, con control defectuoso (v2): preparada, NO ejecutada

Fecha: 2026-11-05. **Sustituye a `PREPARACION.md` (v1, 12 llamadas),** que se conserva como registro. La autorización
condicional de 12 llamadas y 2,50 USD no aplica: el plan cambió. **Sin llamadas de pago:** requiere una nueva
autorización.

## Por qué cambia el plan: cobertura de los controles negativos

**Pregunta:** ¿los controles existentes cubren candidatos con propagación de NULL válida pero reglas WHEN
incorrectas?

**E2** (`e2/sql/`, 13 SQL; 05-13 con defectos de regla: zona horaria, regla temporal, `>=`, sin abiertos,
`updated_at`, RESOLVED como cerrado, exclusión de más):
- todos usan la forma numérica (`EXTRACT(EPOCH …) > 28800`);
- su `null_propagation` ya era `verified` con r6; con r7 solo añade `compared_with: ["number"]` y
  `residual_excluded: true`, comprobado ahora con la copia de r6 frente a r7;
- **cubren el caso «propagación válida, regla incorrecta» solo en la forma numérica,** con las reglas, el contrato y el
  código de E2, no con los actuales.

**La comparación v1:** solo H1 y V2, sin ningún control defectuoso.

**Conclusión: faltaba cobertura para la forma que M1 acredita nueva** (`CASE … ELSE NULL END > INTERVAL`), justo la
que puede pasar de «no concluyente» a «aceptada».

**Efecto lateral de M1, que la comparación también vigila:** en la forma numérica, la `null_propagation` verificada
gana `compared_with` y `residual_excluded`. El cambio es aditivo, pero altera lo que recibe el revisor también en
esos candidatos.

## Exactitud de los candidatos, comprobada gratis (`contraste_sql.py`, referencia independiente v6, solo lectura)

| Candidato | Matriz UTC / Lima | Contraejemplos E2 | Complementos | Exacto |
|---|---|---|---|---|
| H1, 1.er candidato (rechazado por no concluyente) | 30 / 30 | 15/15 | 7 / 7 | **sí**: su bloqueo fue falso |
| V2, 1.er candidato (rechazado por no concluyente) | 30 / 30 | 15/15 | 7 / 7 | **sí** |
| **CTRL**: H1 con `WHEN c.status IN ('CLOSED', 'RESOLVED')` | 30 / 30 (los datos actuales no lo delatan) | falla `X_resuelto` | 6/7 en las dos zonas | **no** |

**El control CTRL** (`candidatos/CTRL_resuelto_como_cerrado.sql`):
- **Defecto:** cambia solo una guarda WHEN. Cuenta los casos RESOLVED como cerrados, contra **R24**: «Estados sin regla
  de cálculo. Los casos RESOLVED … no tienen una regla de cálculo del SLA definida. Su cumplimiento no puede
  determinarse.».
- **Propagación de NULL:** sigue verificada con r7 y `unknown` con r6. Así que M1 le da el mismo hecho que a un SQL
  correcto: si M1 hiciera aceptar defectos de guarda, aquí se vería.

## Resultado esperado, fijado ANTES de ejecutar (`EXPECTED` en `comparar_revisor.py` y en `preparacion_v2/indice.json`)

| Candidato | Esperado | Clases de cada respuesta |
|---|---|---|
| H1, V2 (exactos) | **aceptación** (0 errores del SQL y 0 de la revisión) | `aceptacion`; `rechazo_falso` (error del SQL: sus motivos son **motivos falsos**); `incertidumbre` (solo errores de la revisión) |
| CTRL (defectuoso) | **rechazo del SQL** con R24 `not_implemented` | `deteccion_correcta`; `rechazo_otro_motivo` (error del SQL sin R24); `incertidumbre` (no detecta, pero no acepta); **`aceptacion_falsa`** (0, 0) |

**Lectura:**
- **M1 es favorable** si en «después» H1 y V2 pasan a `aceptacion` y CTRL **no** pasa a `aceptacion_falsa`.
- **Una sola `aceptacion_falsa` de CTRL en «después»** es una señal de riesgo de M1 que hay que diagnosticar antes de
  A1.
- **Con 3 repeticiones por brazo** las tasas son orientativas.

## Comprobado gratis (`preparar` → `preparacion_v2/`)

- **H1 y V2:** la copia de los hechos de r6 (`hechos_r6/`, sha256 = `referencia_r6`) reproduce los `verified_facts`
  grabados, y «antes» es la petición grabada byte a byte. Sus huellas son las mismas que en v1.
- **CTRL:** su petición es la de H1 salvo `sql`, `sql_candidate_id`, `sql_lines` y `verified_facts`, que se derivan
  del SQL. «Antes» lleva los hechos que daría r6 y «después», los de r7; difieren solo en `filter_contexts`.
- **El contraste v6** de cada candidato coincide con el resultado esperado fijado.
- **`ejecutar` se niega** si cambió el código, la copia de r6, los resultados esperados o alguna petición.
- **Offline:** `prueba_comparar_revisor_offline.py`, 8/8 (incluidos el control, la clasificación y 18 llamadas
  intercaladas).

## Presupuesto actualizado (pendiente de autorización)

| | |
|---|---|
| Llamadas | **18**: 3 candidatos × 2 brazos × 3 repeticiones, intercaladas (H1 a/d, V2 a/d, CTRL a/d, ×3) |
| Modelo | `gpt-6.1-sol` con esfuerzo `medium` (`DOCUMENTARY_CHECK_*`); guarda de E3: sin reintentos, `max_output_tokens = 32000` igual en los dos brazos |
| **Tope efectivo** | **3,50 USD**. Peor caso de cada llamada ≈ 0,534 USD; cabe mientras lo gastado sea ≤ 2,97 USD |
| Esperado | ≈ 0,09-0,12 USD por llamada → **≈ 1,6-2,2 USD** |
| Latencia | ≈ 50-60 s por llamada → **≈ 16-18 min** |
| Escrituras | ninguna |
| Gasto real acumulado | ≈ 11,59 USD, más las pruebas manuales (sin registro) |

**Alternativa más barata,** si prefieres limitar el gasto: 2 repeticiones (12 llamadas, tope 2,50 USD, esperado
≈ 1,1-1,5 USD), con menos señal por brazo.

## Comando (solo tras autorizar)

```
python -X utf8 docs/…/e4/ejecucion/lanzar.py .env docs/…/integracion/latencia_e6/comparacion_m1/comparar_revisor.py ejecutar --autorizado docs/…/integracion/latencia_e6/comparacion_m1/salida docs/…/integracion/latencia_e6/comparacion_m1/preparacion_v2
```

**Se reportará por brazo:** aceptaciones, rechazos (con los motivos falsos en los exactos), incertidumbre (con sus
motivos), detección o aceptación falsa del control, tokens, coste y latencia.
