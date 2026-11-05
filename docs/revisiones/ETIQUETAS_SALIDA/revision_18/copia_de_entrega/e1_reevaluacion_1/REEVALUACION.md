# E1 — corrección de A y B, criterio de excepción y reevaluación 1 (sin llamadas)

Fecha: 2026-11-01. Sin llamadas de pago. La ejecución original (`../ejecucion/`) no se ha tocado y sigue
registrada como **fallida** (ronda 1: 2/6; 8 llamadas; 0,3287 USD). Esta reevaluación no la sustituye.

`base_original/` conserva el evaluador, las referencias, el arnés y los dos servicios documentales tal como se
congelaron (10/10 ficheros con el sha256 de `../ejecucion/congelado/indice.json`).

## 1. Diagnóstico

### A — «Si ambos tiempos son iguales» (evaluador)

Las 6 respuestas v6 ponen `b8.i3.u1` («…estrictamente mayor…») y `b8.i3.u2` («Si ambos tiempos son iguales,
todavía no existe incumplimiento.») en la misma obligation. La frase es una continuación anafórica («ambos
tiempos») y, según el propio contrato («una frase y su continuación forman una sola regla»), va con su
antecedente. La referencia exigía `kind=exception`: imponía una segmentación. **Error del evaluador.**

### B — `applies_when` vacío en «Fechas necesarias» (evaluador)

Reconstrucción de lo que recibe el comprobador (`_render`, `diagnostico_e1.py`, `render` de las 4 respuestas
aceptadas): texto completo de la regla, contexto, tipo, `applies_when` y relaciones de excepción. En la llamada 6,
R17 llega con «Para un caso abierto (OPEN o IN_PROGRESS) son necesarias…» y «Para un caso cerrado (CLOSED)
son necesarias…» en su texto; cada condición está en la misma unidad que su consecuencia. Ningún código
determinista usa `applies_when` (`decide` no lo lee), y la validación de producción solo admite en él citas
literales del texto o del contexto de la regla: **vacío no puede quitar información al comprobador.** Lo que sí la
pierde es separar condición y consecuencia en reglas distintas (p. ej. partir la fila «HIGH | 8 horas»), y eso no
lo medía la referencia. **Error del evaluador.**

### Fórmula de casos abiertos como exception (modelo, sin pérdida de significado)

Criterio general (ahora en el contrato de extracción, sin términos del dominio):

> Una regla es **exception** de otra si, para casos a los que esa otra regla *tal como está escrita* ya da un
> resultado, da uno distinto (los excluye, los declara no determinables o los calcula de otra forma). Si la otra
> no da resultado para esos casos (p. ej. presupone un dato que no tienen) o da el mismo, la regla la **completa,
> concreta o aclara**: es obligation o prohibition con sus condiciones en `applies_when`.

Aplicado a la página v6:

| Enunciado | Frente a | Resultado de la otra regla para esos casos | Criterio |
|---|---|---|---|
| Casos abiertos: hasta la hora actual (b8.i1) | «El SLA mide … hasta su cierre» (b7) | ninguno: un caso abierto no tiene cierre | obligación condicional |
| Casos cerrados: hasta el cierre (b8.i2) | b7 | el mismo | obligación condicional |
| «Si ambos tiempos son iguales…» | desigualdad estricta | el mismo (no hay incumplimiento) | aclaración (misma regla) |
| Fecha de cierre en casos abiertos «aunque tenga valor» (b14) | b7 | sí: hasta ese cierre | exception |
| Faltan fechas / son inconsistentes (b8.i5, b15) | desigualdad estricta | sí, para fechas inconsistentes (decide) | exception |
| Estados sin regla de cálculo (b18) | desigualdad estricta | sí (decide) | exception |
| RESOLVED con fecha de cierre (variante) | b18 | sí (no determinable) | exception |

Efectos comprobados (deterministas, sobre las respuestas grabadas):

1. **Validación:** las dos correcciones de la ronda 1 se debieron a esto: r11 (casos abiertos) clasificada
   exception, y r15 (faltan fechas) la nombraba en `exception_of`; la validación prohíbe una excepción de una
   excepción. Con r11 como obligación, ese enlace habría sido válido. En la llamada 5 la corrección quitó además la
   desigualdad estricta de los objetivos de r15 (los dejó en b7 y b8.i2).
2. **Comprobador:** con r11 exception, b7 llega con `exceptions: [R(r11)]`; como obligación (llamada 6), b7 llega
   sin relación. La lista de 36 reglas del brazo B (revisión 17) daba b7 y b8.i1 como reglas independientes,
   sin relaciones, y en sus 10 comprobaciones registradas (brazo B y Sol, 5 SQL cada una) b7 (R08) y la
   desigualdad (R11) se decidieron implemented las 10 veces: no hay efecto medido de esa relación en el
   comprobador. No es una prueba para E2.
3. **Limitación del contrato (sin cambiar):** con el criterio, la variante necesita dos excepciones encadenadas
   (RESOLVED con cierre → b18 → desigualdad), que la validación prohíbe. La variante sigue siendo
   representable (b18 como obligación condicional y la excepción de RESOLVED sobre ella, como en la llamada 6).
   Permitir excepciones encadenadas relajaría una validación: queda como decisión, no implementado.

Una clasificación que se aparta del criterio pero conserva la relación (o no la necesita) no cambia lo que el
comprobador recibe para decidir: el evaluador la informa como **aviso**. Una relación equivocada o inventada es
**error**.

## 2. Corrección acotada

Producción (solo el contrato de extracción, `documentary_rule_service.py`): descripción de `kind` y de
`exception_of` y una frase del prompt con el criterio; dice de antemano que `exception_of` solo nombra obligation
o prohibition (ya lo exigía la validación). Sin términos del dominio (prueba). Cambia `CONTRACT_SHA256`: invalida
la caché de reglas, como debe. Sin cambios en la estructura, la validación, el comprobador ni la arquitectura.

Evaluación (fuera de producción, nunca enviada al modelo):

- **A:** `grouped_with` sustituye a la `exception` obligatoria: la frase llega con su antecedente, en la misma
  regla (mismo bloque o elementos hermanos de la lista) o aislada como exception de la desigualdad.
- **B:** la condición cuenta si está en `applies_when`, en el contexto de la regla o en su propio texto dentro
  del mismo bloque que la consecuencia. Se añaden comprobaciones que sí pueden fallar: prioridad y objetivo de
  cada fila de la tabla, y la frase de b14 que solo tiene la condición en su etiqueta.
- **Criterio:** `exception_targets` (objetivo admitido si es exception; error si no), excepciones no previstas
  (error), `criterion_kind` (aviso) y `unambiguous_texts` (error).
- Variantes: el umbral cambia la fila de HIGH; el caso retirado quita su objetivo; la excepción añade RESOLVED.
- El arnés de E1 evalúa ahora cada intento (inicial y corrección) por separado y lo resume; la ejecución
  original no se puede reevaluar con él porque no guardaba el intento inicial evaluado (se hace aquí, aparte).

## 3. Reevaluación de las 8 respuestas grabadas (`reevaluar.py` → `reevaluacion.json`)

| Llamada | Entrada | Intento | Validación | Original | Corregido | Avisos |
|---|---|---|---|---|---|---|
| 1 | v6 | inicial | rechazada (r15→r11) | no pasa (A) | no pasa (validación) | 3 |
| 2 | v6 | corrección | aceptada | no pasa (A) | **pasa** | 2 |
| 3 | v6_umbral | inicial | aceptada | no pasa (A) | **pasa** | 5 |
| 4 | v6_caso_retirado | inicial | rechazada (r15→r11) | no pasa (A) | no pasa (validación) | 3 |
| 5 | v6_caso_retirado | corrección | aceptada | no pasa (A) | **pasa** | 3 |
| 6 | v6_excepcion | inicial | aceptada | no pasa (A+B) | **pasa** | 3 |
| 7 | 98518_v3 | inicial | aceptada | pasa | pasa | 0 |
| 8 | 524322_v2 | inicial | aceptada | pasa | pasa | 0 |

Atribución:

- **Errores del evaluador:** A (4 de 4 entradas v6) y B (1). Ningún otro defecto con los criterios corregidos,
  tampoco con las comprobaciones nuevas (filas de la tabla, b14, objetivos de excepción, excepciones no
  previstas, ambigüedad).
- **Errores del modelo:** los 2 intentos iniciales rechazados por la validación de producción (mismo defecto,
  corregido en la única corrección). Desviaciones del criterio (avisos, no deciden): r11 como exception en 5 de 6
  respuestas v6; b14 nunca como exception (6/6); b18 como exception solo en la llamada 2; b8.i5 como
  obligación en las llamadas 3 y 6, y b15 en la 3.
- Las desviaciones se produjeron sin el criterio en el contrato; su efecto en la repetición está por medir.

Esto **no** es un resultado de E1: 6 de 18 extracciones, una sola ronda, con el contrato anterior.

## 4. Pruebas

- `verificar_reglas_automaticas.py`: clase nueva `ReglasEvaluadorCorregidoTests` (9 pruebas; formas equivalentes
  de A aceptadas y 7 contraejemplos rechazados: aislada sin relación, informativa, excepción de otra regla,
  agrupada con otra regla, agrupada a través de bloques, límite omitido, límite marcado ambiguo; B: applies_when
  vacío con la condición en el texto, condición de otro bloque solo con enlace explícito, condición por la
  etiqueta; criterio: desviación = aviso, objetivo equivocado y excepción no prevista = error; contrato sin
  términos del dominio; la validación sigue rechazando excepción de excepción).
- Migraciones justificadas (codificaban el error B: tomaban applies_when vacío como condición perdida):
  `ReglasExtractionMeaningTests.test_lost_applicability_condition` (ahora: fila HIGH partida);
  `prueba_e1_offline`: «condición perdida» de 98518 → «excepción inventada»; «no_condition» de la variante →
  «informative»; la parada de la ronda 2 → fila HIGH informativa. La prueba de corrección comprueba además que
  el intento inicial y la corrección se registran y evalúan por separado.
- Resultados: regresión completa (copia sin mutar) 1214 pruebas, 1177 aprobadas, 37 omitidas (archivadas),
  0 fallidas; `prueba_e1_offline.py` 16/16. Controles negativos: 11/11 mutantes detectados por su prueba
  (`mutantes_resultado.txt`: agrupación de A desactivada, aislada sin relación aceptada, agrupación entre
  bloques, B solo por applies_when, texto de otro bloque, contexto ignorado, excepción no prevista aceptada,
  destino de excepción sin validar, avisos como errores, ambigüedad sin comprobar, criterio retirado del contrato).

## 5. Repetición propuesta (no autorizada)

E1-R1: misma definición que E1 con el contrato y el evaluador corregidos; congelación nueva en
`../repeticion_1/` (comprobación de versiones y huella de código, sin llamadas); 6 entradas × 3 repeticiones;
gpt-6.1-sol, esfuerzo medium (sin cambio de modelo); 32 000 tokens de salida; sin reintentos; una corrección por
extracción con solo errores de la validación de producción; mismas reglas de parada (ronda 1 completa; fallo en
la ronda 1 → parada al terminarla; rondas 2-3 → primera que no pasa; límite de llamadas o presupuesto →
inmediata). Pasa con 18/18 sin errores del evaluador corregido; avisos e intentos iniciales se informan aparte.

Presupuesto: máximo **36 llamadas**; peor caso por llamada 0,37-0,41 USD (cota de entrada +666 bytes por el
criterio); observado en E1 0,014-0,059 USD por llamada (media 0,041; salida máxima 4 124 tokens). Esperado
≈ 0,8-1,3 USD con 18-24 llamadas, ≈ 2,2 USD con 36 al máximo observado. **Tope propuesto: 3,00 USD** (el arnés
solo envía una llamada si gasto + su peor caso ≤ tope). Sin coste: 2 descargas de Confluence y la comprobación de
disponibilidad.
