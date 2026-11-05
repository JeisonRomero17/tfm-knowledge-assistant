# Secuencia C5a → C5b de E4, tras el cambio de C5b — preparada para autorizar (no ejecutada)

Fecha: 2026-11-03. Arnés: `repetir_c5.py`. Reutiliza `comprobar_e4.py` y `comprobar_e3.py` sin modificarlos.
Congelación: `congelado/`, offline, desde la de E4. Pruebas sin red: `prueba_c5_offline.py`, 5/5.

## Alcance

- **Solo** C5a («Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.») y C5b («¿Y
  cuántas son en total?»), una vez cada uno, **en la misma conversación**. C5b solo se ejecuta si C5a pasa.
- **No se repiten** C1-C4 de E4 (aprobados), ni E3a ni E3b.
- **Mismos modelos que E4** (`comprobar_e3.ENV`): Sol medium en la generación y la reparación SQL; gpt-5.4-mini en
  el resto, incluidos el intérprete y el revisor del estado.
- **Mismo aislamiento:** historial en memoria con el contrato de producción, almacén documental en memoria y
  PostgreSQL y Confluence solo en lectura.
- **Mismos criterios** que en E4 (`comprobar_e4.evaluate`):
  - **C5a:**
    - comunes;
    - 5 filas, todas de la referencia;
    - ninguna REJECTED;
    - cada número y estado en la respuesta.
  - **C5b:**
    - comunes;
    - historial del turno anterior cargado;
    - una fila igual a la referencia (**18**);
    - la respuesta contiene el valor.
- **Diagnóstico, no criterio:**
  - `[ANALYSIS STATE REVIEW INCONCLUSIVE]`;
  - correcciones del estado y de la síntesis;
  - SQL ejecutado;
  - llamadas por formato.

## Resultado esperado

- **C5a:** igual que en E4. Se esperan `WHERE ("status" <> 'REJECTED') LIMIT 5` y 5 facturas no rechazadas.
- **C5b:**
  - mismo ámbito con `changes=[]`;
  - si el revisor objeta `status` como presentación y lo tipifica, la objeción queda no concluyente y no consume la
    corrección;
  - SQL de conteo con `"status" <> 'REJECTED'` y **sin LIMIT**;
  - resultado 18.

## Presupuesto y límites

| | |
|---|---|
| Ejecuciones | **1** por turno (2 turnos) |
| Llamadas máximas | **15 por turno, 30 en total** |
| Tope | **1,00 USD** (el arnés compara lo gastado más el peor caso de cada llamada con lo restante) |
| Llamadas previstas | C5a ≈ 8 (E4: 8, con una corrección de síntesis); C5b ≈ 8-9 (alcance, plan, estado ×2, plan de salida, generación Sol, revisión, síntesis), 11-12 con correcciones o reparación |
| Coste de referencia | E4: C5a 0,0565 USD; C5b se detuvo en 0,0102 |
| Peor caso por llamada | Sol ≈ 0,50-0,58; mini ≈ 0,58-0,61 |
| **Esperado** | **≈ 0,10-0,15 USD** |
| Latencia | ≈ 1-2 min de carga de BGE-M3 + ≈ 1-2 min |

Gasto real acumulado: **9,34 USD**. Con el tope, como máximo 10,34.

## Reglas de parada

- **Antes de la primera llamada** (lecturas gratuitas), se detiene sin llamar si:
  - el código no es idéntico al congelado;
  - alguna página de Confluence no está en su versión;
  - alguna de las dos referencias SQL, releídas en solo lectura, difiere de la congelada;
  - la salida ya tiene contenido.
- **Durante la ejecución:**
  - un límite del arnés detiene el turno y el siguiente;
  - si C5a no pasa, C5b no se ejecuta;
  - sin reintentos del SDK ni repeticiones; solo la reparación y las correcciones de producción;
  - sin cambios de código ni de criterios.
- **Después:** si falla, se conserva la evidencia y se diagnostica antes de corregir o repetir.

## Lo que puede mostrar y lo que no

- **Si pasa:** el seguimiento conversacional queda validado **una vez** con este código.
- **Si C5b falla porque el revisor no tipifica su objeción**, el cambio no se ha ejercitado. Se distinguirá en el
  diagnóstico.
- **No mide la variabilidad.** Siguen pendientes la comprobación desde el frontend y la integración.

## Uso (tras autorizar)

Con la clave de `prototype/.env`, mediante el lanzador de E4 (`../ejecucion/lanzar.py`, sin mostrarla):
`repetir_c5.py ejecutar --autorizado …\e4\seguimiento_c5b\ejecucion\salida …\e4\seguimiento_c5b\congelado`.
