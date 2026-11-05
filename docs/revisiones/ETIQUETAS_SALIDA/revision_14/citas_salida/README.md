# E6, revisión 14 · C1 y C2: citas de instrucciones de salida

Estado a 2026-10-30: **implementado; probado localmente con revisores
simulados**.

- Sin llamadas al LLM ni repetición de la consulta real.
- **E6 sigue pendiente.**

Origen: `../diagnostico_d05d7ef08825/README.md`.

## Cambios (`backend/app/services/analysis_state_service.py`)

**C1. Rechazo específico.**

- `normalize_evidence_quote(value, question, key=None, kind=None)`.
- **Mensaje:** al rechazar, el error dice «La key «K» (kind=…) cita «…», que
  no es un fragmento continuo de la pregunta», recuerda la regla de cita
  (`QUOTE_RULE`) y pide conservar sin cambios las citas que no se rechazaron.
- **Llamada:** `resolve` pasa la key y el kind de cada operación.
- **Compatibilidad:** sin `key`, el mensaje empieza igual que antes, así que
  los usos existentes en las pruebas no cambian.
- **Validación:** sigue siendo `find_literal(..., USER_TEXT)`. No se acerca,
  reconstruye ni acepta ninguna cita parcial.

**C2. Dos formas válidas de citar una instrucción en varias partes.**

- **Dónde está la regla:** en la pauta del intérprete (`STATE_SYSTEM_PROMPT`)
  y en el mensaje del único intento de corrección (`QUOTE_RULE`).
- **Formas válidas:** el tramo continuo real con su puntuación original, o una
  key por parte, del mismo `kind`, cada una con su cita continua.
- **Formas que no valen:** unir partes con `;` u otros separadores.

**Lo que no cambia:**

- el modelo de datos (`evidence_quote` sigue siendo una sola cadena);
- el número de llamadas: dos intentos como máximo;
- la validación literal.

## Pruebas (`verificar_citas_salida.py`, nueva hoja; 10 métodos)

| Prueba | Qué comprueba |
|---|---|
| Intentos registrados de `d05d7ef08825` | Siguen rechazados, con 2 llamadas: la tercera decisión disponible no se consume. El error final nombra la key, el kind y la cita de la corrección. El mensaje de corrección nombra la key, el kind y la cita original, no marca como rechazadas `population`, `priority` ni `sla_rule`, e incluye la regla |
| Concatenaciones y cambios de puntuación (5 casos) | Siguen rechazados; el mensaje nombra la key, el kind y la cita exacta |
| Tramos continuos (4 casos) | Son literales y se devuelve el tramo de la pregunta |
| Mensaje sin key | Mantiene su comienzo anterior |
| Pauta del intérprete | Contiene la regla |
| Corrección con el tramo continuo | Se acepta y `request_output` guarda esa instrucción con su descripción y su cita |
| **Corrección con una key por parte** | `request_output` conserva **conjuntamente** las tres instrucciones (agrupación por agente, nombre del agente e inclusión de los casos sin agente con «Sin asignar»), cada una con su descripción y su cita. Ninguna entra en los criterios de selección. El paso SQL se prepara sin error, y las tres citas están literalmente en la consulta del paso y en los mensajes que recibe la generación SQL |
| Una key por parte en el primer intento | Se acepta sin corrección (1 llamada) |
| Key de salida duplicada | Se rechaza («modificaciones duplicadas»), no se sobrescribe |
| El intérprete declara solo una instrucción | El paso SQL recibe igualmente las tres, porque parte de la petición literal. Ninguna instrucción se pierde para la generación |

**Control negativo:** con el mensaje genérico anterior, fallan exactamente las
2 pruebas que exigen la key, el kind y la cita en el error. Las de
conservación siguen pasando, porque no dependen del mensaje.

## Resultados

| Estado | Resultado |
|---|---|
| Anterior (reconstruido en una copia completa) | 1074 de 1074 |
| Con C1 y C2 y la suite nueva | **1084 de 1084**, en la cadena y en todas las clases; sin nombres de `TestCase` repetidos; 1084 métodos `def test_` |

`CITAS_SALIDA.diff` contiene `analysis_state_service.py` (30 inserciones y 5
eliminaciones) y la suite nueva.

## Límites

- **Uso de la información por el modelo:** C1 y C2 dan al único intento de
  corrección la información que le faltaba, pero que use el tramo continuo o
  separe las keys depende del modelo. Si vuelve a unir partes, el paso falla
  igual, porque no hay más reintentos.
- **Exhaustividad de las keys de salida:** el backend no comprueba que el
  intérprete declare todas las instrucciones de salida. La generación SQL las
  recibe igualmente desde la petición literal (última prueba), pero
  `request_output`, que se guarda como referencia para el turno siguiente,
  solo contiene las declaradas.
