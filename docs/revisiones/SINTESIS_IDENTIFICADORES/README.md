# Síntesis de listados SQL con identificadores alfanuméricos (D20)

Estado: **corregido parcialmente; probado localmente**, con la síntesis LLM
simulada. **Sin validación real** posterior.

## Origen

Validación manual de D13, pregunta 2 (`POBLACION_CATALOGO/validacion_manual/`):
"Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su
estado."

- **SQL:** correcto (estructurado, `status <> 'REJECTED'`, `LIMIT 5`).
- **Síntesis:** rechazada tras su única corrección.

| Intento | Defectos registrados |
|---|---|
| 1 | `value_undeclared` en `answer_values[1..5]:identifier` |
| 2 | `claim_not_single_value` en `value_claims[1,3,5,7,9]` y `value_undeclared` en `answer_values[0]:number` |

## Diagnóstico

### Por qué no se observaron los textos

Los registros solo contienen códigos y posiciones. El diagnóstico local
existente (`SYNTHESIS_DEBUG_DIR`) solo registra cuando actúa el revisor de
recuperación, que exige un resultado no completo; este resultado era completo
(`truncated=false`). No se hicieron llamadas reales ni se amplió ese
diagnóstico.

### Reproducción local

Contrato real de la ejecución (SQL, columnas, tamaño y operación), con filas
sintéticas de la misma forma (`FAC-…` en lugar de los números reales) y la
validación real (`_generation_issues`).

| Hipótesis | Firma que produce | ¿Coincide con el registro? |
|---|---|---|
| **Declaraciones:** el intento 1 solo declara "5"; el 2 declara pares (identificador, estado) y omite "5" | Exactamente los códigos y posiciones registrados en ambos intentos | **Sí** |
| **Extracción:** identificador partido (guion no ASCII) | `value_undeclared …:number` | No (el registro dice `:identifier`) |
| **Comparación:** referencia o campo equivocado | `value_mismatch` | No |

**Conclusión, inferida:** el fallo está en las declaraciones generadas.

- En el intento 1 no se declararon los identificadores.
- En el intento 2 se declararon los estados (palabras sin valor, rechazadas
  por el contrato de un solo valor) y se perdió la declaración del número.
- Los identificadores sí se extrajeron completos y se compararon bien con la
  evidencia: en el intento 2 no queda ningún identificador sin declarar.
- Los textos exactos de las declaraciones no se observaron.

### Comprobación de identificadores (punto 3)

El extractor trataba como un solo identificador `FAC-2001`, `**FAC-2001**`,
`(FAC-2001)`, `FAC-2001:`, celdas de tabla, `FAC2001`, `FAC-2001-B` y
`FAC_2001`. **No** los trataba como completos en dos casos:

| Forma | Antes | Consecuencia |
|---|---|---|
| Guion tipográfico (`FAC‑2001` con U+2011, `FAC–2001` con U+2013) | Número `2001` | No casa con la evidencia ASCII |
| Código que empieza por cifras (`2001-FAC`) | Número `2001` | **Un identificador inventado `2001-ABC` se aceptaba** frente a la evidencia `2001-FAC` |

Ninguno de los dos causó el fallo de esta ejecución, pero el segundo debilita
el rechazo de identificadores inventados (punto 4).

## Corrección (`synthesis_service.py`)

1. **Corrección con la lista exacta de valores.** La corrección incluye
   `answer_values`: cada valor de `answer` que exige declaración, con su
   posición, su texto y su tipo.
   - Se calcula con el mismo extractor que valida
     (`_answer_values`, compartido con `_claim_issues`).
   - La instrucción pide una `value_claim` por valor, con su texto exacto,
     conservar las válidas y no declarar nada más (nombres, estados y
     etiquetas no son valores).
   - Responde a los dos errores observados: la omisión y los estados
     declarados.
2. **Identificadores completos:**
   - el guion tipográfico (U+2010 a U+2013) forma parte del identificador y
     se normaliza a `-` al comparar;
   - los códigos que empiezan por cifras con guion o subrayado seguido de
     letras (`2001-FAC`) son identificadores;
   - fechas y horas se reconocen antes; los números y rangos ("del 2001 al
     2005") no cambian.

No hay excepciones por prefijo, por estas facturas ni por la pregunta. La
validación (`_claim_issues`) no se relaja.

## Pruebas (`verificar_identificadores_sintesis.py`, nueva hoja; 12 pruebas)

**Real:** `SynthesisService` (evidencia, validación, corrección y fuentes).
**Simulado:** las respuestas LLM de la síntesis.

- **Diagnóstico:**
  - la hipótesis de declaraciones reproduce exactamente la firma registrada
    de ambos intentos;
  - las hipótesis de extracción y comparación producen otras firmas.
- **Recorrido de corrección:**
  - el intento 1 registrado más un intento 2 conforme da una respuesta
    aceptada, con los cinco identificadores en el cuerpo y
    `evidence_sufficient=true`;
  - la corrección contiene `answer_values` exactos;
  - el intento 2 registrado **sigue rechazándose**.
- **Extracción:**
  - 13 formas de identificador completas, incluidos los guiones tipográficos
    y los códigos con cifras al principio;
  - fechas, horas, números y rangos sin cambios;
  - un guion tipográfico en la respuesta casa con la evidencia ASCII.
- **Rechazos conservados:**
  - identificador inventado;
  - identificador inventado con cifras al principio (antes se aceptaba);
  - declaración que agrupa dos valores;
  - estado declarado como valor;
  - identificador declarado como parámetro de la pregunta;
  - número sin declarar.

**Resultados:**

- antes: 6 fallos y 1 error;
- después: 12 de 12;
- regresión acumulada: 888 de 888, en la cadena y en todas las clases.

Diff aislado: `SINTESIS_IDENTIFICADORES.diff` (264 líneas, 2 archivos).

## Límites

- **Causa inferida, no observada:** se infiere por exclusión de firmas; los
  textos de las declaraciones no se registraron.
- **Depende del modelo:** `answer_values` orienta la corrección, pero no
  garantiza que el modelo la cumpla. Si repite el error, la respuesta sigue
  siendo `synthesis_validation_error`.
- **Primer intento:** sigue dependiendo de que el modelo declare los
  identificadores. La lista solo llega en la corrección.
- **Formas sin cubrir:** códigos que empiezan por cifras sin separador
  (`2001FAC`) y otros separadores tipográficos.
- **Sin validación real.** Requiere repetir la pregunta 2 de la validación
  manual de D13.

## Seguimiento

Segunda repetición real (fallida) y diagnóstico optativo de las declaraciones:
`diagnostico_declaraciones/`.
