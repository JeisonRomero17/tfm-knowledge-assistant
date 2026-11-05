# 2.ª secuencia C5a → C5b de E4 — preparada para autorizar (no ejecutada)

Fecha: 2026-11-03. Arnés: el mismo `repetir_c5.py`, sin cambios; las pruebas sin red `prueba_c5_offline.py` pasan
5/5. Congelación: `congelado_r2/`, offline desde la de E4, idéntica al código final (85 ficheros). La congelación
anterior (`congelado/`) queda superada y el arnés la rechaza.

## Qué cambia respecto a la 1.ª secuencia

Solo el código (ver `../reparacion_c5a/CAMBIOS.md` y `CAMBIOS.md`):
- **Reparación acotada:** si la revisión de la operación nombra un campo no pedido cuya cita del plan es solo
  selección o límite, la reparación puede retirarlo.
- **Objeción no concluyente:** sigue vigente el cambio del revisor del estado en `same_selection` verificado.

Alcance, modelos, aislamiento, criterios y reglas de parada: **los mismos** de `PREPARACION.md`. Son solo C5a y
C5b, en la misma conversación, y C5b solo si C5a pasa.

## Resultado esperado

- **C5a:** 5 facturas no rechazadas, con su número y su estado.
  - Si el plan de salida vuelve a añadir `invoice_id` y la revisión lo nombra, la reparación puede retirarlo
    (`[SQL REPAIR FIELD REMOVAL ALLOWED]`).
  - Si el plan no lo añade, no hay reparación.
- **C5b:** conteo con `"status" <> 'REJECTED'`, sin LIMIT, igual a **18**, con respuesta publicada y evidencia
  válida.
- **Diagnóstico, no criterio:**
  - `[ANALYSIS STATE REVIEW INCONCLUSIVE]`, que solo aparece si el revisor del estado objeta `status` y tipifica la
    objeción;
  - `[SQL REPAIR FIELD REMOVAL ALLOWED]`;
  - las correcciones.

Si una rama nueva no se activa, el éxito del seguimiento se distinguirá de la validación real de esa rama.

## Presupuesto y límites

| | |
|---|---|
| Ejecuciones | **1** por turno (2 turnos) |
| Llamadas máximas | **15 por turno, 30 en total** |
| Tope | **1,00 USD** |
| Llamadas previstas | C5a ≈ 7-9 (con reparación: plan de salida, generación, revisión, reparación, 2.ª revisión, síntesis y las 3 del estado); C5b ≈ 8-9 |
| Coste de referencia | 1.ª secuencia: C5a 0,0626 USD con 7 llamadas (2 Sol). E4: C5a 0,0565 USD |
| Peor caso por llamada | Sol ≈ 0,50-0,58; mini ≈ 0,58-0,61 |
| **Esperado** | **≈ 0,10-0,18 USD** |

Gasto real acumulado: **9,40 USD**. Con el tope, como máximo 10,40.

## Reglas de parada

Las de `PREPARACION.md`:
- antes de llamar, se detiene si el código no es idéntico a `congelado_r2`, si Confluence no está en sus
  versiones, si las referencias SQL difieren o si la salida ya tiene contenido;
- un límite del arnés detiene la secuencia;
- C5b solo si C5a pasa;
- sin reintentos ni repeticiones;
- si falla, se conserva la evidencia y se diagnostica antes de corregir o repetir.

## Uso (tras autorizar)

Con la clave de `prototype/.env`, mediante el lanzador de E4 (`../ejecucion/lanzar.py`, sin mostrarla):
`repetir_c5.py ejecutar --autorizado …\e4\seguimiento_c5b\ejecucion_2\salida …\e4\seguimiento_c5b\congelado_r2`.
