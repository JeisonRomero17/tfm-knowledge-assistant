# Propuesta: hechos de recuperación redactados por el backend

Estado: **aprobada (opción A) e implementada**; ver `README.md`. Precisiones del
usuario aplicadas:

- presupuesto de 2 revisiones;
- sin reintentar la extracción;
- frases fijas solo para causas verificadas;
- cantidades de negocio permitidas en el cuerpo.

## Problema

En la ronda real 2, caso 3 (trace `5e9b551c5fac`), el cuerpo de la respuesta
afirmaba "no se confirma … si existen más registros" con `truncated=true`. El
aviso determinista del final era correcto, pero no corrige un cuerpo que lo
contradice. Una regla más en el prompt ya falló una vez, y reemplazar frases
por expresiones regulares no es fiable ni aceptable.

## Principio

Los hechos de recuperación no los escribe el modelo: los redacta el backend
desde metadatos verificados. El modelo escribe solo el contenido de negocio, y
el backend comprueba que ese contenido no afirme hechos de recuperación ni de
suficiencia.

Tres capas separadas:

| Capa | Fuente | Quién redacta | Cómo se verifica |
|---|---|---|---|
| Hechos de recuperación: resultado parcial, existencia de más filas, total conocido o desconocido, filas recuperadas | `result_size` de cada paso (productor) | backend, con plantillas deterministas | son metadatos del productor |
| Contenido de negocio: datos, listados, valores, conclusiones | evidencia citada | modelo (`answer`) | `value_claims` y el revisor de afirmaciones de recuperación (abajo) |
| Suficiencia para la operación solicitada | `_assess_sufficiency` (causas verificadas) | backend: `evidence_sufficient` y una frase por causa | sin cambios en su cálculo |

## Diseño

1. **Bloque de hechos al principio de la respuesta.**
   - El bloque actual "Resultados limitados o no confirmados" se mueve al
     inicio, como "Alcance de la recuperación", y deja de repetirse al final.
   - Se genera con el mismo `result_size` y las mismas plantillas
     (`result_limit_notes`), una línea por consulta parcial, indeterminada o
     incoherente.
   - Si todo está completo, no hay bloque.
2. **Contexto de solo lectura para el modelo.** Los hechos verificados se
   envían como `retrieval_facts`, y el modelo recibe una instrucción: el
   backend los redacta, y `answer` no debe afirmar nada sobre completitud, más
   registros, totales de recuperación ni suficiencia.
3. **Revisor de afirmaciones de recuperación.** Es una llamada LLM separada,
   con salida estructurada y sin decisión propia.
   - Extrae del cuerpo cada afirmación sobre la recuperación o la suficiencia
     como `{quote, kind}`. Los `kind` son un conjunto cerrado: `partial`,
     `more_exist`, `more_unknown`, `no_more`, `complete`, `total_value`,
     `retrieved_count`, `sufficiency`.
   - El backend comprueba que cada `quote` sea una subcadena literal del
     cuerpo. Si no lo es, la extracción se descarta y se repite una vez.
   - **La decisión es del código, no del revisor:** el cuerpo no puede
     contener afirmaciones de esas clases (opción A, abajo).
   - Si hay alguna, se pide una corrección de la síntesis con los hechos y las
     citas.
   - Si persisten, la síntesis falla con `SynthesisEvidenceError`, igual que
     el resto del contrato. No se publica un cuerpo que contradiga los hechos.
   - **Cuándo se invoca:** solo si alguna evidencia de Monday o SQL tiene
     `truncated` distinto de `False` o metadatos incoherentes. Con resultados
     completos o solo RAG no hay llamada adicional.
4. **Suficiencia.** Si `evidence_sufficient=false`, el backend añade una frase
   fija por causa verificada. Por ejemplo, para `retrieval_limit`: "La operación
   solicitada necesita el resultado completo y la recuperación fue parcial."
   El cálculo de la suficiencia no cambia.
5. **Diagnóstico.** `[SYNTHESIS CORRECTION]` incorpora el código
   `retrieval_assertion_in_body`, con referencias a la posición de la
   afirmación y su `kind`, sin el texto citado.

### Decisión abierta: A frente a B

- **A (recomendada): prohibir en el cuerpo toda afirmación de recuperación o
  suficiencia.** Es simple y determinista, y evita duplicados. Puede producir
  más correcciones al principio.
- **B: permitir las que sean coherentes con los hechos.** El código compararía
  `kind` con `result_size`: por ejemplo, `no_more` o `more_unknown` contradicen
  `truncated=true`, y `complete` contradice `truncated` distinto de `False`.
  Son menos correcciones, pero hay más superficie de error y se repiten los
  hechos.

## Límites

- La extracción depende del modelo revisor. Una afirmación que no extraiga no
  se detecta. Se mitiga con una salida estructurada cerrada, la verificación
  literal de las citas y el hecho de que el modelo de síntesis ya no necesita
  redactar esos hechos.
- Añade una llamada LLM solo cuando hay resultados no completos.
- No resuelve la atribución semántica de los valores de negocio, que sigue
  siendo una limitación documentada de `value_claims`.

## Alcance de archivos

- `synthesis_models.py`: modelo del revisor (`RetrievalAssertionReview`).
- `synthesis_service.py`: `retrieval_facts` en la entrada, llamada al revisor,
  validación literal y decisión, corrección y diagnóstico.
- `execution_scope_service.py`: composición de la respuesta con el bloque de
  hechos al inicio y la frase de suficiencia, sin duplicar el aviso.
- `orchestrator_service.py`: orden con "Información pendiente".
- Fuera de alcance: el cálculo de la suficiencia, el frontend y la API pública.

## Pruebas propuestas

Todas con servicios simulados.

1. **Hechos por estado:**
   - truncado con total desconocido y con total conocido;
   - indeterminado;
   - incoherente;
   - completo (sin bloque);
   - compuesto, con una consulta parcial y otra completa.
2. **Ubicación:** el bloque va al inicio, aparece una sola vez y conserva el
   orden respecto a "Criterios aplicados" e "Información pendiente".
3. **Separación:** cambiar el cuerpo no altera los hechos ni la suficiencia;
   los hechos no dependen de la salida del modelo.
4. **Contradicción del log real:** el cuerpo del caso 3 de la ronda 2
   ("no se confirma … si existen más") se detecta, se corrige con un cuerpo
   sin afirmaciones de recuperación, y se rechaza si persiste.
5. **Revisor:** se rechaza una cita no literal; el revisor no se invoca con
   resultados completos ni solo con RAG; el `kind` está restringido.
6. **Opción A:** una afirmación coherente pero presente en el cuerpo también
   provoca corrección (con la opción B, esta prueba cambia).
7. **Suficiencia:** una frase fija por cada causa; el valor de
   `evidence_sufficient` no cambia.
8. **Diagnóstico:** `retrieval_assertion_in_body` sin texto citado ni valores.
9. **Regresión:** las pruebas de E5/R1 que comprueban el texto del aviso siguen
   válidas, con su nueva posición.
10. **Reglas generales:** los prompts no contienen casos de negocio y no hay
    sustituciones de frases.
