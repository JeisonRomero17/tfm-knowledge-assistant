# E1-R1 — ejecución única (2026-11-01): resultado

Autorización: una ejecución en prototype_r18; ≤ 36 llamadas; ≤ 3,00 USD; 32 000 tokens de salida por llamada
(incluido razonamiento); sin reintentos del SDK; una corrección por extracción solo con errores de producción;
sin excepciones encadenadas (limitación conservada; la variante se representa con las formas válidas del
contrato actual). Sin cambios de criterios durante ni después de la ejecución.

## Congelación (`congelado/`, sin llamadas al LLM)

85 ficheros con sha256 (`congelado/indice.json`). Las 6 entradas son idénticas a las de E1 (mismo sha256 del
HTML; 98518 v3 y 524322 v2 releídas en solo lectura con la versión esperada). Respecto de E1 solo cambian el
contrato de extracción (`documentary_rule_service.py`), el arnés (evaluación por intento; tope 3,00), el
evaluador y las cuatro referencias v6: las correcciones de `../reevaluacion_1/REEVALUACION.md`. Clave cargada
desde `prototype/.env` por `lanzar_e1.py`, sin mostrarla.

## Resultado

Disponibilidad: `gpt-6.1-sol`. **Pasa: 18/18** (3 rondas completas; sin parada). Ninguna respuesta incompleta;
modelo y esfuerzo devueltos = los fijados.

| Ronda | v6 | v6_umbral | v6_caso_retirado | v6_excepcion | 98518_v3 | 524322_v2 |
|---|---|---|---|---|---|---|
| 1 | pasa (1) | pasa (1) | pasa (1) | pasa (1) | pasa (1) | pasa (1) |
| 2 | pasa (1) | pasa (1) | pasa (1) | **inicial rechazado → corrección pasa (2)** | pasa (1) | pasa (1) |
| 3 | pasa (1) | pasa (1) | pasa (1) | pasa (1) | pasa (1) | pasa (1) |

Entre paréntesis, llamadas. **Intentos iniciales:** 17/18 aceptados por la validación y aprobados por el
evaluador. **Corrección (1):** ronda 2, v6_excepcion: «r32: exception_of apunta a r28, que es exception.» — la
excepción de RESOLVED sobre «Estados sin regla de cálculo», clasificada a su vez exception: la cadena que la
validación no admite. La corrección (solo con ese error) la representó de forma válida y pasó. El intento
inicial no tenía errores de significado según el evaluador (pasaría sin la limitación).

**Errores del evaluador:** ninguno en las 18 extracciones finales.

**Avisos del criterio (no deciden), 20 en 12 de las 18:**

| Aviso | Veces |
|---|---|
| b14 «la fecha de cierre no interviene…» no clasificada exception | 10 |
| b18 «no tienen una regla de cálculo…» no clasificada exception | 5 |
| b21 «no se cuenta como incumplido ni como cumplido» clasificada exception | 2 |
| b8.i1 casos abiertos («hasta la fecha y hora actual») clasificada exception | 2 (5/6 en E1) |
| b8.i5 «Si faltan las fechas…» no clasificada exception | 1 |

## Coste y latencia

| | |
|---|---|
| Llamadas | 19 de 36 (18 extracciones + 1 corrección) |
| Coste | **0,6846 USD** (cota: entrada sin caché a 5,00 USD/M) de 3,00 |
| Por llamada | 0,0084-0,0619 USD; salida máxima 5 018 tokens (de 32 000), razonamiento máximo 1 779 |
| Latencia | 6,9-58,1 s por llamada; 645 s en total |

Registro completo: `salida/entradas.jsonl` (entrada de cada llamada), `salida/llamadas.jsonl` (respuesta completa
de la API sin claves, objeto parseado —texto de la respuesta = objeto parseado en 19/19—, tokens, coste,
latencia), `salida/rep*_*.json` (cada intento con su validación y su evaluación por separado),
`salida/resumen.json`. Ninguna marca de las referencias aparece en las entradas. El aviso de serialización de
Pydantic en `consola.txt` es del volcado de la respuesta (campo genérico `parsed`); no afectó al registro.

## Alcance

E1-R1 valida la extracción automática con este modelo sobre 6 entradas (página v6, tres variantes locales y dos
páginas reales) frente a referencias escritas por el autor de la corrección. No valida la comprobación por regla
(E2), el flujo completo (E3) ni la regresión real (E4), que siguen sin autorización, ni E6. Limitación vigente:
excepciones encadenadas no admitidas (costó 1 corrección en 3 extracciones de la variante).
