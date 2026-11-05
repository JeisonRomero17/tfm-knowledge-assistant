# Comparación acotada de modelos de síntesis (mini frente a Sol) — preparada para autorizar (no ejecutada)

Fecha: 2026-11-03. Arnés: `comparar_sintesis.py`. Congelación: `congelado/`, offline. Pruebas sin red:
`prueba_comparacion_offline.py`, 8/8. **Producción no cambia.** No se repiten C5a ni C5b.

**Objetivo:** comprobar si cambiar el modelo de síntesis resuelve el fallo de C5a (2.ª secuencia,
`../seguimiento_c5b/ejecucion_2/RESULTADO.md`) antes de añadir lógica para reconstruir declaraciones.

## Diseño

**Entradas:** las dos peticiones de síntesis grabadas del fallo, reconstruidas con el código de producción
(`SynthesisService.synthesize`) a partir de los pasos grabados de C5a. Antes de llamar se exige que sean
**idénticas byte a byte** a las grabadas.
- **`inicial`:** la generación inicial (llamada 7). Es la misma petición que recibió mini.
- **`correccion`:** la corrección única (llamada 8). Producción la construye a partir del 1.er intento grabado de
  mini, con los defectos de ese intento y `sql_reference_fields`. **No se encadena** una corrección propia de cada
  brazo; así se aísla el punto exacto del fallo y las dos peticiones son iguales para ambos brazos.

**Brazos.** Son las únicas diferencias; lo demás es igual que en el original:

| | mini (control) | sol |
|---|---|---|
| `model` | gpt-5.4-mini | gpt-6.1-sol |
| `reasoning` | sin (como en producción) | `{'effort': 'medium'}` |
| `max_output_tokens` | sin (como en producción) | 32 000 (lo fija la guarda, como en E3) |
| `instructions`, `input`, `text_format` | idénticos | idénticos |

**Repeticiones:** 3 por petición y brazo, es decir **12 llamadas**. Se hacen en orden alterno (mini, sol, mini,
sol…), sin reintentos y sin parar al primer éxito.

**Mismo contrato y mismas validaciones:** `SynthesisGeneration`, `SYNTHESIS_SYSTEM_PROMPT` y los validadores de
producción (`_generation_issues`, `_claim_issues`) sobre la evidencia grabada.

## Evaluación de cada salida (determinista)

| Criterio | Cómo se mide |
|---|---|
| **Aceptada por producción** | La regla real de esa petición. 1.er intento: sin evidencias inválidas, sin referencias ausentes y sin ningún defecto. Corrección: la regla de rechazo del 2.º intento |
| **Respuesta correcta** | El cuerpo contiene número y estado de las 5 filas y ningún identificador ajeno a ellas |
| **Cobertura de filas** | Filas cuyo número y estado aparecen en el cuerpo (de 5) |
| **Referencias válidas** | Sin defectos en `value_claims` ni evidencias inválidas |
| **Conservación** (solo `correccion`) | Las declaraciones válidas del 1.er intento grabado (aquí, «5» con `result_summary.returned_count`) que siguen presentes en el nuevo cuerpo deben estar declaradas y ser válidas |

**Categoría:**
- **`correcta`** si se cumplen a la vez: aceptada, respuesta correcta y conservación;
- **`incorrecta`** en otro caso;
- **`no_concluyente`** si falla el proveedor.

**Comprobado offline con las respuestas grabadas de mini:** el 1.er intento sale `incorrecta` (referencias
`rows.*`, aunque el cuerpo era correcto) y la corrección grabada también (pierde «5»). La misma corrección con «5»
conservado sale `correcta`.

## Presupuesto y límites

| | |
|---|---|
| Llamadas | **12**: 6 mini, 6 Sol |
| Peor caso por llamada (guarda, antes de enviar) | mini 0,586-0,590 USD (128 000 de salida); Sol 0,385-0,412 USD (32 000 de salida) |
| Coste real de referencia | mini en la ejecución grabada: 0,0066 (inicial) y 0,0039 (corrección) |
| Sol estimado | ≈ 0,04-0,06 por llamada (entrada 5,4-6,8 k a 5,00/M; salida y razonamiento ≈ 1-3 k a 10,00/M) |
| **Esperado** | **≈ 0,27-0,40 USD** |
| **Tope** | **1,50 USD**; el arnés deja de llamar si lo gastado más el peor caso de la siguiente llamada lo supera |
| Latencia | ≈ 2-4 min, sin cargar BGE-M3 |

Gasto real acumulado: **9,46 USD**. Con el tope, como máximo 10,96.

## Reglas de parada

- **Antes de llamar** se detiene si:
  - el código o las entradas grabadas cambiaron desde la congelación;
  - alguna petición reconstruida no es idéntica a la grabada o a su huella congelada;
  - la salida ya tiene contenido.
- **Durante la ejecución:** un límite de la guarda (llamadas, presupuesto, modelo sin tarifa, `responses.create`)
  detiene las restantes. Un fallo del proveedor se registra como `no_concluyente` y no se reintenta.
- **Sin cambios de código ni de criterios** durante la prueba. No se repiten las ejecuciones.

## Qué puede concluir y qué no

- **Si Sol es `correcta` en `correccion` (3/3) y mini no:** el modelo explica el fallo de esta corrección. Antes de
  cambiarlo haría falta:
  - hacer configurable la etapa de síntesis (`llm_config`), con mini por defecto;
  - validar el flujo completo (C5a → C5b).
- **Si Sol es `correcta` en `inicial`:** con Sol, este caso no habría necesitado corrección.
- **Si ambos fallan:** el cambio de modelo no basta, y la reutilización determinista de declaraciones verificadas
  (opción 1 del diagnóstico) vuelve a ser la vía.
- **Evidencia limitada:**
  - dos peticiones de un solo caso y tres repeticiones;
  - no mide la variabilidad general ni el flujo completo;
  - la corrección que recibe Sol es la construida a partir del 1.er intento de mini, no del suyo.

## Uso (tras autorizar)

Con la clave de `prototype/.env`, mediante el lanzador de E4 (`../ejecucion/lanzar.py`, sin mostrarla):
`comparar_sintesis.py ejecutar --autorizado …\e4\comparacion_sintesis\ejecucion\salida …\e4\comparacion_sintesis\congelado`.
