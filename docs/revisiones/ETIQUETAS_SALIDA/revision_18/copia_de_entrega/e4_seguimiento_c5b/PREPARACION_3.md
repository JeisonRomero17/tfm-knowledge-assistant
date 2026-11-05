# 3.ª secuencia C5a → C5b de E4, con la síntesis en Sol medium — preparada para autorizar (no ejecutada)

Fecha: 2026-11-03. Arnés: `repetir_c5.py`, con `SYNTHESIS_ENV`. Pruebas sin red: `prueba_c5_offline.py`, 5/5.
Congelación: `congelado_r3/`, offline desde la de E4 e idéntica al código final (85 ficheros). La congelación
anterior (`congelado_r2/`) queda superada y el arnés la rechaza.

## Qué cambia respecto a la 2.ª secuencia

- **Síntesis:** gpt-6.1-sol con `reasoning` medium en la generación inicial y en la única corrección (llm_config
  `synthesis`, `../sintesis_configurable/CAMBIOS.md`). La guarda limita la salida de Sol a 32 000 tokens.
- **Sin cambios:**
  - generación y reparación SQL en Sol medium; planificación, estado, plan de salida, revisiones y revisor de
    recuperación en mini;
  - historial en memoria y PostgreSQL y Confluence solo en lectura;
  - los criterios de `comprobar_e4.evaluate`;
  - las reglas de parada;
  - las ramas anteriores siguen en el código: reparación acotada de campos y objeción no concluyente en
    `same_selection`.
- **C5b solo se ejecuta si C5a pasa**, lo que incluye publicar una respuesta válida: `success`, respuesta publicada,
  5 filas de la referencia, ninguna REJECTED y cada número y estado en la respuesta. Se ejecuta en la misma
  conversación.

## Resultado esperado

- **C5a:** 5 facturas no rechazadas con número y estado, y respuesta publicada con referencias válidas.
- **C5b:** conteo con `"status" <> 'REJECTED'` y sin LIMIT, igual a **18**, con respuesta publicada y evidencia
  válida.
- **Diagnóstico, no criterio:**
  - correcciones de síntesis;
  - `[SQL REPAIR FIELD REMOVAL ALLOWED]`;
  - `[ANALYSIS STATE REVIEW INCONCLUSIVE]`;
  - SQL ejecutado;
  - llamadas por formato y modelo.

  Una rama que no se active no se declarará validada con el modelo real.

## Presupuesto

| | |
|---|---|
| Ejecuciones | **1** por turno (2 turnos) |
| Llamadas máximas | **15 por turno, 30 en total** |
| Tope | **1,00 USD** |
| Llamadas previstas | C5a ≈ 7-9 (estado ×3, plan de salida, generación Sol, revisión, síntesis Sol, +1 si hay corrección o reparación); C5b ≈ 8-10 (alcance, plan, estado ×2, plan de salida, generación Sol, revisión, síntesis Sol) |
| Coste de referencia | 2.ª secuencia: C5a 0,0642 USD (síntesis en mini). Síntesis con Sol en la comparación: 0,006-0,033 USD por llamada |
| Peor caso por llamada | Sol ≈ 0,39-0,58; mini ≈ 0,58-0,61 |
| **Esperado** | **≈ 0,13-0,25 USD** |
| Latencia | ≈ 1-2 min de carga de BGE-M3 + ≈ 2-3 min |

Gasto real acumulado: **9,55 USD**. Con el tope, como máximo 10,55.

## Reglas de parada

Las de `PREPARACION.md`, sin cambios:
- antes de llamar, se detiene si el código no es idéntico a `congelado_r3`, si Confluence no está en sus versiones,
  si las referencias SQL difieren o si la salida ya tiene contenido;
- un límite del arnés detiene la secuencia;
- C5b solo si C5a pasa;
- sin reintentos ni repeticiones;
- si falla, se conserva la evidencia y se diagnostica antes de corregir o repetir.

## Uso (tras autorizar)

Con la clave de `prototype/.env`, mediante el lanzador de E4 (`../ejecucion/lanzar.py`, sin mostrarla):
`repetir_c5.py ejecutar --autorizado …\e4\seguimiento_c5b\ejecucion_3\salida …\e4\seguimiento_c5b\congelado_r3`.
