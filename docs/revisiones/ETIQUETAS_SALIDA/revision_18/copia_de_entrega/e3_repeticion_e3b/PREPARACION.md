# Repetición única de E3b tras la opción 1 — preparada para autorizar (no ejecutada)

Fecha: 2026-11-01. Arnés: `repetir_e3b.py` (reutiliza `comprobar_e3.py` sin modificarlo). Congelación:
`congelado/` (sin red ni LLM, desde `congelado_2`; rehecha tras el cambio de la reparación, la anterior queda en
`congelado_superado_1/` y el arnés la rechaza).

## Qué se repite y qué no

- **Solo E3b**: «¿Cuántos casos de prioridad HIGH hay en Cobalto por estado?», **una vez**, por
  `OrchestratorService.ask`, sin repetir automáticamente. Solo la reparación de producción, si corresponde.
- **E3a no se ejecuta.** Se conserva su validación (2.ª E3, `ejecucion_2/`, 14/14). Efecto del cambio sobre su
  recorrido: ninguno en la petición. Su plan ya declaraba `group_by`, de modo que la vía ya era SQL completo; la
  prueba `test_e3a_generation_request_is_byte_identical` reproduce su generación con el código nuevo y obtiene la
  misma petición, byte a byte. Lo único nuevo es una línea de log, `[SQL STRUCTURED CAPABILITY]`. Su petición
  de reparación (documental explícita) también es idéntica byte a byte (`test_e3a_repair_request_is_byte_identical`).
- **Igual que en la 2.ª E3:**
  - modelos (`comprobar_e3.ENV`): gpt-6.1-sol medium en la generación y la reparación SQL y en las etapas
    documentales; gpt-5.4-mini en el resto;
  - guarda, aislamiento (turno y consulta pendiente en memoria, almacén documental en memoria, PostgreSQL y
    Confluence solo en lectura) y los **6 criterios** de `evaluate_e3b`:
    - sin error;
    - `success`;
    - sin paso fallido;
    - sin llamadas documentales (por formato);
    - resultado igual a la referencia (CLOSED 2, IN_PROGRESS 4, OPEN 4);
    - la respuesta contiene cada fila.
- **Cambia** solo el código de `text_to_sql_service.py` y `sql_service.py` (opción 1 y vía conservada en la
  reparación, `../opcion1/CAMBIOS.md`) y se añade el propio arnés. `congelado/indice.json` registra los tres ficheros en `code_changed_since_base`.
- **Diagnóstico, no criterio:**
  - la vía elegida (`[SQL GENERATION MODE]`);
  - si la decidió la comprobación de capacidades (`[SQL STRUCTURED CAPABILITY]`);
  - la reparación y su motivo;
  - las llamadas por modelo y formato.

## Antes de la primera llamada (paradas gratuitas)

El arnés se detiene sin llamar en cualquiera de estos casos:
- el código difiere del congelado;
- una página de Confluence no está en su versión congelada;
- la consulta de referencia, en solo lectura, no devuelve las filas congeladas;
- la salida ya tiene contenido.

## Presupuesto y límites

| | |
|---|---|
| Ejecuciones | **1** (solo E3b) |
| Llamadas máximas | **15** (las mismas que la E3b autorizada antes) |
| Tope | **1,00 USD** (el arnés compara el gasto más el peor caso de cada llamada antes de enviarla) |
| Llamadas previstas | 8 sin reparación: planificación, estado (2), plan de salida, generación (Sol), revisión de criterios y revisión de operación (mini), síntesis. 11 con reparación (+ Sol y 2 revisiones); ≤ 15 incluso con una corrección del plan, de la síntesis y del revisor de recuperación |
| Coste por llamada (real en la 2.ª E3) | mini ≈ 0,001-0,009; generación Sol ≈ 0,04 (E3b) - 0,05 (E3a); reparación Sol ≈ 0,06 |
| Peor caso por llamada | Sol ≈ 0,50-0,58; mini ≈ 0,58-0,61 (128 000 tokens de salida, sin límite en producción) |
| **Esperado** | **≈ 0,06-0,15 USD** |
| Latencia | ≈ 1-2 min de carga de BGE-M3 + 1-3 min |

Gasto real acumulado hasta ahora: **9,03 USD**. Con el tope, como máximo 10,03.

## Lo que la repetición puede mostrar y lo que no

- **Si pasa:** la pregunta sin documentación queda validada **una vez** con estos datos y este código. No mide
  la variabilidad.
- **Si no pasa:** se diagnostica sin ajustar durante la ejecución, igual que antes.
- **Reparación:** si el SQL completo necesita la única reparación, esta sigue en SQL completo (mismo contrato que
  la generación) y el backend no ejecuta una reparación estructurada (`../opcion1/CAMBIOS.md`, «Reparación»).
  Reproducido offline con el plan de E3b: antes podía perder la agrupación; ahora no.
- **No cubre:**
  - las preguntas en las que una cita amplia mezcla un filtro con texto nuevo. Ese caso va a SQL completo, que
    es lo conservador, y no se ha probado con el LLM;
  - la ingesta y persistencia de estructuras y reglas, E4, la integración y el frontend.

## Uso (tras autorizar)

Con la clave de `prototype/.env` (como antes, mediante `lanzar.py`, sin mostrarla):
`repetir_e3b.py ejecutar --autorizado <dir_salida> …\e3\repeticion_e3b\congelado`.

Pruebas del arnés sin red: `prueba_repeticion_offline.py`, 4/4. El arnés de la 2.ª E3 sigue en 9/9.
