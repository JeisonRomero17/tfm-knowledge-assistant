# E3 (2.ª) — preparada para autorizar (no ejecutada)

Igual que la 1.ª E3 (`PREPARACION.md`: alcance, aislamiento, criterios y reglas de parada), con estos cambios:

- **Modelos:** gpt-6.1-sol medium en la generación y la reparación SQL (llm_config `sql_generation`), además de la
  extracción y la comprobación documentales; gpt-5.4-mini en planificación, estado, revisión de predicados, plan
  de salida, revisiones de criterios y de operación y síntesis. El revisor documental no cambia.
- **Código:** el de `hechos_temporales/CAMBIOS.md` (modelo configurable; hechos del instante actual; prompt del
  revisor documental). Congelado en `congelado_2/` (mismas 36 páginas y versiones y misma referencia E3b que la 1.ª:
  CLOSED 2, IN_PROGRESS 4, OPEN 4; solo cambian los cuatro ficheros de producción y el arnés).
- **E3b:** «sin llamadas documentales» se comprueba por formato (extracción y comprobación), no por modelo, porque
  Sol también genera SQL.
- La 1.ª E3 (`ejecucion/`) se conserva fallida.

## Presupuesto, límites y parada

| | E3a | E3b |
|---|---|---|
| Ejecuciones | 1 | 1, solo si E3a supera todos los criterios (incluida la comparación del SQL) |
| Llamadas máximas | **40** | **15** |
| Sol (32 000 tokens de salida) | extracción de las páginas de la evidencia (1.ª E3: 3 páginas, 0,012-0,055 cada una), generación (≈ 0,05-0,06), comprobación por candidato (≈ 0,08-0,09), reparación si corresponde (≈ 0,06) | generación (≈ 0,05-0,06), reparación si corresponde |
| mini (sin límite de producción) | ≈ 8-12 llamadas, ≈ 0,003-0,01 cada una | ≈ 6-9 |
| Peor caso por llamada | Sol ≈ 0,37-0,59; mini ≈ 0,58-0,62 | ídem |
| Esperado | **≈ 0,25-0,6 USD** (1.ª E3: 0,34 con mini en generación) | **≈ 0,07-0,2 USD** |
| **Tope** | **3,00 USD** | **1,00 USD** |
| Latencia | ≈ 1-2 min de carga de BGE-M3 + 3-8 min | ≈ 1-3 min |

Total: **≤ 55 llamadas y 4,00 USD**. Sin reintentos del SDK ni repeticiones de preguntas; solo la reparación de
producción. Antes de empezar: mismo código que `congelado_2` y cada página de Confluence en su versión. Modelos sin
tarifa fijada y `responses.create`, bloqueados. Pruebas del arnés 9/9 y controles negativos de la 1.ª preparación
10/10 (el arnés solo cambió en `ENV` y en la comprobación por formato de E3b, cubierta por su prueba).

Uso (tras autorizar), con la clave de `prototype/.env` como antes:
`comprobar_e3.py ejecutar --autorizado <dir_salida> …\e3\congelado_2`.

Sigue pendiente en cualquier caso: ingesta y persistencia de estructuras y reglas, E4, integración y frontend.
