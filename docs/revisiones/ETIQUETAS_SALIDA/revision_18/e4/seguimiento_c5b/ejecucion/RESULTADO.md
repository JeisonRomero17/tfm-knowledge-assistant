# Secuencia C5a → C5b (2026-11-03): resultado y diagnóstico

**Autorización:** una ejecución con `../congelado`, ≤ 15 llamadas por turno, ≤ 30 en total y ≤ 1,00 USD. C5b
solo si C5a pasaba, en la misma conversación. Sin correcciones ni repeticiones.

**Verificaciones previas:** todas pasaron (código igual al congelado, páginas en su versión, las dos referencias SQL
iguales).

**Evidencia** (`salida/`): `C5a_seguimiento_listado/` (entradas y respuestas completas sin claves, `log.txt`,
`respuesta.json`) y `resumen.json`; la consola está en `consola.txt`. Sin cambios de código ni de criterios.

## Resultado: no pasa; C5b no se ejecutó

| Turno | Resultado | Llamadas | USD |
|---|---|---|---|
| C5a listado | **no pasa** (`sql_compilation_error`, sin respuesta) | 7 (2 Sol, 5 mini) | 0,0626 |
| C5b total | **no ejecutado**: C5a no pasa (regla de la secuencia) | 0 | 0 |

**Coste real: 0,0626 USD.** Gasto real acumulado: **9,40 USD**.

- **SQL ejecutado:** ninguno.
- **Respuesta:** ninguna (`status=failed`).
- **`[ANALYSIS STATE REVIEW INCONCLUSIVE]`:** **no se activó**. C5a es una petición nueva, sin `same_selection`,
  y su revisión del estado usó el contrato anterior (`AnalysisStateReview`). C5b no llegó a ejecutarse.
- **No hay validación real del seguimiento ni de la rama nueva.**

## Diagnóstico de C5a (sin corregir)

1. **Plan de salida** (mini). Además de «con su número» (`invoice_number`) y «y su estado» (`status`), declaró como
   campo pedido `invoice_id`, con la cita «5 facturas de Atlas», que es la selección y el límite, no un campo. En
   E4 y el 2026-10-29 no ocurrió.
2. **Generación** (Sol, vía estructurada): proyectó `invoice_id`, `invoice_number` y `status`, `WHERE status <>
   'REJECTED'` y `LIMIT 5`, fiel al plan de salida.
3. **Revisión de la operación** (mini): `valid=false`, con un `output_fields` tipificado: «devuelve invoice_id…
   pero la petición solo solicita el número y el estado». **Es correcta** respecto a la pregunta, pero contradice
   el plan de salida.
4. **Única reparación** (Sol): quitó `invoice_id`, lo que corregía el defecto señalado.
5. **Barrera determinista** (`assert_repair_preserves_output`): «La reparación cambió la salida solicitada: campo
   invoice_id». Conserva los campos del intento fallido, así que rechazó la reparación y el resultado fue
   `sql_compilation_error`. **No se publicó nada incorrecto.**

**Clasificación:**
- **Fallo de regresión** (C5a pasó en E4 y el 2026-10-29), causado por la **variabilidad del plan de salida**
  (gpt-5.4-mini), que añadió un campo no pedido.
- **Debilidad de diseño que lo agrava:**
  - la barrera de reparación protege como «salida pedida» un campo que solo el plan del modelo declaró, aunque la
    revisión tipificada lo señale como no pedido;
  - la única reparación no puede corregir ese defecto, porque cualquier corrección queda bloqueada;
  - es una contradicción entre dos juicios del modelo (plan de salida y revisión) que la barrera resuelve a favor
    del primero.

**No lo causa ningún cambio reciente:**
- el cambio de C5b solo actúa en `same_selection`, y C5a usó el contrato anterior de la revisión;
- la opción 1 de E3b (capacidad estructurada) no intervino, porque es un listado sin agregación;
- la barrera de reparación y el plan de salida son anteriores a la revisión 18.

## Opciones (no aplicadas; requieren tu decisión)

1. **Barrera de reparación acotada** (determinista). Una reparación puede retirar un campo solo si:
   - la revisión de la operación lo señaló con un `issue` tipificado `output_fields`;
   - la cita de ese campo en el plan de salida no es una petición de campo: está dentro del tramo de un criterio de
     selección o del límite, con la misma comprobación de tramos de la opción 3.

   Los demás campos se siguen conservando. Se prueba offline con este recorrido grabado.
2. **Coherencia del plan de salida antes de generar:** un campo cuya cita coincide solo con la selección o el
   límite no se acepta como campo pedido; se marca y el plan se corrige una vez. Previene el defecto, pero añade una
   posible llamada.
3. **Modelo del plan de salida configurable** y comparación sobre la petición grabada (con coste).
4. **Repetir la secuencia** para estimar la variabilidad (con coste; no corrige).

Recomiendo la 1, sin llamadas, porque resuelve la contradicción sin añadir llamadas ni relajar la barrera en otros
casos. Después, una ejecución única de C5a → C5b, si la autorizas.

## Qué queda validado y qué no

- **Sin cambios respecto a E4:** C1-C4 aprobados. C5a y C5b no quedan validados con el código actual.
- **La rama nueva de C5b sigue sin validación real.**

No se repitieron los demás casos ni E3a/E3b. No se integró nada. La base activa, Monday y Confluence solo se
leyeron, y el historial quedó en memoria (1 turno).
