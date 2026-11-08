# Vínculo entre valores declarados y filas de la evidencia

Fecha: 2026-11-08. **Implementado** en `backend/app/services/value_binding_service.py` y aprobado por el usuario para las dos contradicciones. Pruebas en la cadena: `verificar_vinculo_valor_fila.py`. Sin validar con el LLM.

## Problema

`_claim_issues` comprueba que un valor exista en el campo declarado. Con filas reales de E3b, «CLOSED: 4 / IN_PROGRESS: 2» se aceptaba: ambos valores existen en
`case_count`, aunque en filas distintas.

## Qué no es esto

**No es una garantía general de atribución.** Segmentar el texto es una protección adicional: detecta algunas contradicciones cuando la frase nombra literalmente una
entidad de la evidencia. Una respuesta que pase no queda demostrada como bien atribuida. La exactitud sigue midiéndose con referencias independientes.

## Regla

Solo para evidencia SQL o Monday citada con 2 o más filas, y solo con declaraciones `evidence_value`:

1. **Unidad:** línea o fila de tabla, después frase. Solo se divide en cláusulas si nombra varias entidades **y** cada parte con valor nombra su entidad y viceversa.
2. **Entidad:** celdas de texto o identificador de columnas que distinguen filas, el texto más largo primero («Ana María» no cuenta como «Ana») y con límite de palabra (`OPEN` no
   coincide en `REOPENED`). Sin normalizar ni traducir.
3. **Comprobación:** para cada valor de la unidad, el **campo declarado** en su `value_claim`, leído en la fila que nombra la unidad. No vale cualquier número de la fila. Debe nombrar **una sola fila**: si no, no es inequívoca.
4. El `row` declarado no decide: en la E3b real el modelo declaró un `4` con la fila 1 y lo usó también para otra fila con el mismo valor, y era correcto.

## Clasificación

| Clase | Significado | Efecto |
|---|---|---|
| `vinculado` | El campo declarado de esa fila contiene el valor | Acepta |
| **`contradiccion_valor`** | La unidad nombra una entidad y el campo declarado de esa fila no contiene el valor | **Defecto** |
| **`contradiccion_etiqueta`** | Una clave única y una etiqueta de otra fila en la misma unidad | **Defecto** |
| `sin_entidad` | Ninguna entidad reconocible; incluye etiquetas traducidas | No bloquea, se registra |
| `varias_entidades` | Varias entidades que no se pueden repartir | No bloquea, se registra |
| `filas_no_unicas` | La entidad corresponde a varias filas | No bloquea, se registra |
| `referencia_invalida` | La referencia ya no acredita el valor | La rechaza su comprobación propia |
| `no_interpretable_comparacion` | Negación o comparación: la frase puede no asignar el valor a la entidad | No bloquea, se registra |
| `derivado`, `parametro` | Se verifican por sus vías actuales | Sin cambio |
| `otra_fuente` | Declarado sobre un documento o el tamaño del resultado | Sin cambio |

**Por qué las clases no comprobadas no bloquean:** en ellas el analizador no ha probado ningún error; solo no sabe leer la frase. Bloquearlas fallaría respuestas correctas
(«A y B tienen 1 y 2 respectivamente», etiquetas traducidas) a cambio de ninguna prueba. Se cuentan como `no_comprobados`: no se presentan como validadas.

**Una contradicción** usa la corrección única actual; si persiste, `SynthesisEvidenceError`, como cualquier otro defecto. Códigos: `value_row_contradiction`, `label_row_contradiction`. El log
`[SYNTHESIS CORRECTION]` solo lleva posiciones y campos. Un contador `[SYNTHESIS VALUE BINDING]` por clase, sin valores.

## Cambio en producción

- `value_binding_service.py` (análisis) y `SynthesisService._binding_issues`, llamada desde `_claim_issues`. Reutiliza `_value_tokens`, `_same_token` y `_answer_values`. Si el análisis falla, se registra como no comprobado: ni valida ni bloquea.
- **Sin cambios** en el prompt de generación ni en el contrato `ValueClaim`: la petición al modelo es la misma.

## Los ocho valores sin fila de la simulación anterior

Eran valores que no pertenecen a ninguna fila, así que no vincularlos era lo correcto:

| Valor | Veces | Origen |
|---|---|---|
| `10` («Hay 10 casos en total») | 1 | Suma: declarada como `derivation` |
| `5` («Aquí tienes 5 facturas») | 1 | Cantidad del listado, no de una fila |
| `8` («SLA de 8 horas») | 6 | Dato documental |

Con el campo declarado, ahora se clasifican como `derivado` u `otra_fuente`, y no quedan valores sin entidad.

## Resultado (sin llamadas)

**Controles** (`verificar_vinculo_valor_fila.py`, 52 pruebas, con dominios inventados y la E3b real grabada):

| Control | Resultado |
|---|---|
| Totales intercambiados, en lista y en prosa | Detectados |
| Valor presente en la fila, pero en otro campo | Detectado |
| Etiqueta de otra fila, SQL y estado de Monday | Detectado |
| Negación de una etiqueta | No bloquea |
| Nombres parecidos: `Ana` / `Ana María`, `OPEN` / `REOPENED`, `A-1` / `A-10` | Distinguidos |
| Etiquetas traducidas | `sin_entidad`, no bloquea |
| Varias métricas por fila; métrica de otra fila | Aceptadas; detectada |
| Valores repetidos en dos filas | Aceptados |
| Misma etiqueta en dos filas | `filas_no_unicas`: no bloquea |
| Referencia ya inválida | No añade una contradicción |
| Corrección única; contradicción persistente | Corrige; no se publica |
| Totales derivados | No bloquean |
| Varias entidades en una cláusula, comparaciones | No bloquean |

**Respuestas reales** (`simular_respuestas_reales.py` → `simulacion.json`), con sus `value_claims` y su evidencia grabadas:

| Medida | Resultado |
|---|---|
| Generaciones reales distintas | 29; 18 con 2 o más filas (16 SQL, 2 Monday) |
| Valores vinculados a su fila por el campo declarado | 60 |
| Derivados / de otra fuente | 1 / 7 |
| Sin entidad o no interpretables | 0 |
| Bloqueos sobre respuestas reales | **0** |
| Valores permutados entre filas | **10 de 10 detectados** |
| Declaraciones `evidence_value` con fila | 68 de 79 |

Límites de esta evidencia: pocas respuestas, solo 2 tablas de Monday, ninguna etiqueta traducida y los controles son permutaciones numéricas del mismo campo. Las etiquetas intercambiadas
solo están probadas con datos inventados.

## Sigue dependiendo del modelo

| Caso | Por qué |
|---|---|
| **Métricas intercambiadas en la misma fila** | Cada valor existe en su campo: «9 pedidos, 3 días» con pedidos=3 y días=9 no se detecta |
| **Etiquetas traducidas intercambiadas** | No hay entidad literal |
| Significado de la métrica | «Hay 9 registros» citando un identificador |
| Pronombres, rankings y referencias entre frases | Fuera de la unidad |
| Valores documentales | Sin filas |
| Que la propia evidencia sea correcta | Otra capa |

**Riesgo residual:** una expresión de comparación fuera de la lista cerrada puede clasificarse como contradicción. Tendría una corrección y, si persiste, fallo controlado.
