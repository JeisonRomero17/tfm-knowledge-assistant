# Repetición V1 → V2 con referencia_r4 (2026-11-05): resultado

**Autorización:** una ejecución, ≤ 40 llamadas por turno, ≤ 80 en total y ≤ 2,00 USD de límite efectivo conjunto.
V2 solo si V1 pasaba. Sin reintentos adicionales. Escrituras de caché e historial autorizadas.

**Verificaciones previas:** todas pasaron (backend idéntico a `referencia_r4`, 36 estructuras, 0 reglas, Confluence
en sus versiones, referencias iguales).

**Evidencia:** `salida/V1_e6_extraccion/` (las 11 peticiones y respuestas, sin claves; log; contraste),
`salida/resumen.json`, `consola.txt`, `estado_final.txt`. Sin cambios de código ni de criterios.

## Resultado: V1 interrumpido por falta de crédito en OpenAI; V2 no ejecutado

**Causa:** en la llamada 10 (tercera extracción, página 98518) y en la 11 (síntesis), OpenAI respondió **`429
insufficient_quota` / `credit_balance_exhausted`** («You have no credits remaining»).
- **Es un fallo externo de la cuenta,** no de validación ni de código.
- El paso SQL quedó `external_service_error`, sin respuesta publicada.
- Sin reintentos: el SDK tiene `max_retries=0` y no hay reintentos del arnés.

### 1. Exactitud del SQL y respuesta publicada: no evaluables

- Se generó un candidato SQL (Sol, vía SQL completa) y pasó la revisión de criterios (mini).
- La comprobación por regla no llegó a ejecutarse (faltaban las reglas de 98518), así que **el SQL no se ejecutó**.
  No hay contraste con la referencia v6: matriz, contraejemplos y complementos no se evaluaron.
- **Respuesta publicada:** ninguna (`respuesta.json` vacío).

**Observación** (diagnóstico, no criterio):
- el intérprete del estado devolvió **un único ámbito al primer intento**, sin corrección ni
  `SINGLE_POPULATION_ERROR`;
- la revisión del estado lo aceptó;
- el plan de salida y la generación siguieron su curso.

Es la primera vez con el contrato aclarado. No es una validación: una sola ejecución, y el turno no terminó.

### 2. Extracción y persistencia en V1: parcial, coherente

| Página | Extracción | Guardada en `documentary_rules` |
|---|---|---|
| 524322 v2 | sí: 7 reglas, al 1.er intento | sí, `model = gpt-6.1-sol`, huella `70248f1d…` |
| 524330 v6 | sí: 33 reglas, al 1.er intento | sí, `model = gpt-6.1-sol`, huella `2334fa27…` |
| 98518 v3 | **no:** 429 antes de responder | no |

- **Criterios cumplidos:** `reglas_extraidas_y_guardadas` y `paginas_extraidas_iguales_a_guardadas`. Las páginas
  registradas en el log son exactamente las de las filas nuevas, todas con el modelo de extracción configurado.
- **Primera escritura real de la caché de reglas en la base activa.**
- No es una persistencia completa de la evidencia de E6: falta 98518, y en E3a la evidencia fue 295216, 524330 y
  98518, mientras que aquí la recuperación incluyó 524322.

### 3. Reutilización sin extracción en V2: no ejecutado

V1 no pasó. Por la regla autorizada, V2 no se ejecutó, así que la reutilización desde la base **sigue sin
comprobarse en real**.

### 4. Llamadas y coste

| | |
|---|---|
| Llamadas | 11 en V1: 9 completadas (6 mini, 3 Sol) y 2 rechazadas con 429 (Sol); V2: 0 |
| **Coste real** (uso registrado de las 9 completadas) | **0,1663 USD** |
| Coste imputado por la guarda | 0,9688 USD, porque imputa a su peor caso las llamadas fallidas tras enviarse (0,3658 + 0,4367). Las dos llamadas con 429 no registraron tokens |
| Límite efectivo | no se alcanzó (2,00 USD; 80 llamadas) |
| Gasto real acumulado | 10,05 + 0,17 ≈ **10,22 USD**; 11,02 si se cuenta lo imputado por la guarda |

### 5. Escrituras realizadas en la base activa

- 2 filas en `documentary_rules` (524322 v2 y 524330 v6). Se conservan, sin borrar nada.
- `conversation_turns` sigue en 382: el turno terminó con una excepción y no se guardó.
- Datos de negocio, estructuras (36) y Confluence: sin cambios.

## Consecuencias para una nueva ejecución (sin aplicar; requieren tu decisión)

1. **Crédito:** hay que recargar la cuenta de OpenAI antes de cualquier llamada. Eso lo haces tú.
2. **Reglas ya guardadas:** el arnés se niega a ejecutar V1 si `documentary_rules` no está vacía, para que V1
   ejercite la extracción sin borrar nada. Con las 2 filas actuales, una repetición se detendría antes de llamar.
   Las alternativas:
   - **a)** borrar esas 2 filas. Es destructivo y requiere tu autorización expresa;
   - **b)** cambiar la parada previa para exigir solo que **falte al menos una página de la evidencia**. V1
     extraería 98518 (y cualquier página nueva) y reutilizaría 524322 y 524330, es decir, un recorrido mixto. V2
     comprobaría después la reutilización completa. Es un cambio del arnés, no de producción, con pruebas;
   - **c)** ejecutar solo V2 como prueba de reutilización. No sería completa, porque falta 98518 y se extraería.
3. **La evidencia recuperada varía entre ejecuciones** (524322 frente a 295216). Los criterios de E6 no dependen de
   qué páginas se recuperen, sino del contraste del SQL con la referencia v6.

No se corrigió ni se repitió nada. Los otros siete casos no se repitieron. Sin fusión con `main`.
