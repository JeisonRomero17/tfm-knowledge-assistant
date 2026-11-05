# 2.ª repetición única de E3b tras las opciones 1 y 3 — preparada para autorizar (no ejecutada)

Fecha: 2026-11-01. Arnés: el mismo `repetir_e3b.py`, sin cambios (reutiliza `comprobar_e3.py`, tampoco
modificado). Congelación: `congelado_r2/`, sin red ni LLM, desde `congelado_2`, con la huella del código final.
La congelación anterior (`congelado/`) queda superada y el arnés la rechaza.

## Qué se repite y qué no

- **Solo E3b**, una vez: «¿Cuántos casos de prioridad HIGH hay en Cobalto por estado?». Solo la reparación de
  producción, si corresponde. Sin reintentos del SDK.
- **E3a no se ejecuta.** Su validación se conserva y su recorrido no cambia. Con sus respuestas grabadas, sus
  peticiones de **generación, reparación y síntesis** con el código final son idénticas a las validadas
  (pruebas `test_e3a_*`).
- **Igual que en la 1.ª repetición:**
  - modelos (`comprobar_e3.ENV`): Sol medium en la generación y la reparación SQL y en las etapas documentales;
    gpt-5.4-mini en el resto, incluida la síntesis;
  - guarda, aislamiento y paradas previas: código igual al congelado, páginas en su versión y referencia igual a
    las filas congeladas;
  - los **6 criterios**: sin error, `success`, sin paso fallido, sin llamadas documentales, resultado igual a la
    referencia (CLOSED 2, IN_PROGRESS 4, OPEN 4) y la respuesta contiene cada fila.
- **Cambia** solo el código de `synthesis_service.py` (opción 1) y `text_to_sql_service.py` (opción 3); ver
  `../opciones_1_3/CAMBIOS.md`.
- **Diagnóstico, no criterio:**
  - vía elegida y `[SQL STRUCTURED CAPABILITY]`. Con la opción 3 debería aparecer aunque mini declare `group_by`,
    porque el backend detecta la dimensión por sí mismo;
  - correcciones de síntesis y sus defectos;
  - llamadas por formato.

## Qué puede mostrar y qué no

- **Si pasa:** la pregunta sin documentación queda validada **una vez** con estos datos y este código.
- **Si la síntesis vuelve a citar `rows`,** la corrección recibirá ahora las columnas reales. Que el modelo las
  use no está demostrado: es lo que mide esta prueba.
- **No mide la variabilidad.** Sigue pendiente, en cualquier caso: la ingesta y persistencia de estructuras y
  reglas, E4, la integración y el frontend.

## Presupuesto y límites

| | |
|---|---|
| Ejecuciones | **1** (solo E3b) |
| Llamadas máximas | **15** |
| Tope | **1,00 USD** (el arnés comprueba gasto + peor caso antes de cada llamada) |
| Llamadas previstas | 8 sin correcciones; 9 con la corrección de síntesis (como en la 1.ª repetición); 11-12 si además hay reparación |
| Coste real de referencia | 1.ª repetición: 9 llamadas, 0,0616 USD (Sol 0,030; mini 0,002-0,006 cada una) |
| Peor caso por llamada | Sol ≈ 0,50-0,58; mini ≈ 0,58-0,61 |
| **Esperado** | **≈ 0,06-0,15 USD** |
| Latencia | ≈ 1-2 min de carga de BGE-M3 + 1-2 min |

Gasto real acumulado: **9,09 USD**. Con el tope, como máximo 10,09.

## Comprobaciones hechas (sin llamadas)

- **Regresión completa:** 1256 pruebas, 1219 aprobadas, 37 archivadas, 0 fallidas.
- `prueba_repeticion_offline.py` 4/4 y `prueba_e3_offline.py` 9/9, con el arnés sin cambios.
- **Mutantes: 19/19 detectados por su prueba** (`../opciones_1_3/mutantes_resultado.txt`). Son 14 de la ronda
  interrumpida del 2026-11-01 y los 5 pendientes, completados el 2026-11-03 uno por uno: los 3 de la opción 1,
  `reparacion_estructurada_ejecutada` y el antiguo superviviente, con su subcaso añadido. En cada invocación, la
  base sin mutar pasa las 1256 pruebas.
- **Congelación verificada el 2026-11-03:** el código actual (84 ficheros) es idéntico a `congelado_r2`. Las 36
  páginas congeladas están presentes y la salida prevista (`ejecucion_2/`) no existe.

## Uso (tras autorizar)

Con la clave de `prototype/.env`, mediante el lanzador (sin mostrarla):
`repetir_e3b.py ejecutar --autorizado <dir_salida> …\e3\repeticion_e3b\congelado_r2`, con
`<dir_salida>` = `…\repeticion_e3b\ejecucion_2\salida`.
