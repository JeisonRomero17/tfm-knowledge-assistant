# Valores expresados semánticamente en el compilador estructurado

Estado: implementación local probada con servicios simulados.

- **Validado en real (2026-10-28, ronda 2, trace `d9c8591af90f`):** las
  constantes semánticas en el compilador estructurado. Con
  `accredited_derivations`, la generación declaró `value_source=derived`
  y compiló `total_amount < '0'` sin reparación. Detalle en
  `docs/revisiones/EJECUCION_REAL_2026-10-28/`.
- **Validado en real, por otra ruta:** al repetir la pregunta reportada, el
  plan de salida (`[SQL OUTPUT PLAN]`) marcó el campo del filtro con
  `derivation: "expression"`. Por eso la generación usó SQL libre
  (`[SQL GENERATION MODE] sql`) con `WHERE i.total_amount < 0`, revisado por
  el validador semántico. Esa ejecución valida el resultado vacío de E5/R1
  (comprobación D), pero no el compilador estructurado ni
  `value_source=derived`.
- **No se forzará la ruta estructurada** cambiando la pregunta ni añadiendo
  excepciones. La cobertura de esa ruta sigue en
  `verificar_valores_semanticos.py` (simulada). Queda pendiente hasta que una
  consulta real la elija por sí misma.

## Fallo observado

Pregunta: `Muéstrame las facturas de Atlas cuyo importe total sea negativo.`

1. **Estado de análisis:** correcto. `amount_total_negative` se registró como
   `kind=membership`, con `origin=user`.
2. **Generación:** produjo `total_amount lt ["0"]`.
3. **Compilación:** falló con
   `amount_total_negative: las cantidades estructuradas no coinciden con el criterio vigente. Esperadas=[]; recibidas=['0']`.
4. **Reparación:** quitó el operando (`lt` con `values=[]`) y la compilación
   volvió a fallar con "Cantidad de valores incompatible con el operador".

**Causa confirmada en el código.** El problema está en `compile_structured_query`
(`structured_sql_service.py`). Para cada criterio `origin=user`, exigía que el
conjunto de números de `values` fuera igual al de las cifras escritas en su
statement. "Negativo" fija el 0 sin escribirlo, y no había forma de declarar
esa procedencia: la única salida aceptada era quitar el número. Además, nada
impedía que una reparación retirara el operando. Esta vez falló, pero una
sustitución por `IS NOT NULL` habría compilado.

## Corrección

- **Procedencia declarada.** `SQLCondition.value_source` admite `literal`,
  `derived` o `documentation`. El valor por defecto (`null`) es `literal` para
  `origin=user` y `documentation` para `origin=documentation`, que es el
  comportamiento anterior.
- **Constante derivada.** Requiere `derivation`, con `meaning` (enumeración
  cerrada) y `expression_quote`. La cita original es literal en la statement,
  y la justificación es el significado, que el backend comprueba con el léxico
  cerrado `SEMANTIC_CONSTANTS`:

  | Significado | Operador |
  |---|---|
  | negativo | `<` |
  | positivo | `>` |
  | no negativo | `>=` |
  | no positivo | `<=` |
  | la palabra que nombra el cero | cualquier comparación |

  Condiciones adicionales:
  - Solo admite el valor 0.
  - Solo se aplica a columnas numéricas y a criterios `origin=user`.
  - Una negación cercana no reconocida ("sin importe negativo") vuelve la
    expresión ambigua, y se rechaza.
- **Procedencias incoherentes.** Se rechaza:
  - `documentation` en un criterio del usuario;
  - `literal` en un criterio documental;
  - `derivation` fuera de `derived`.
- **Validación numérica intacta.** Las cifras literales siguen debiendo
  coincidir con la statement. Las derivadas no cuentan como literales, y la
  validación documental no cambia.
- **Reparación.** El error de compilación explica cómo declarar la constante
  y prohíbe quitar el operando. `SQLService.ask` aplica
  `assert_repair_preserves_conditions` antes de ejecutar una reparación
  estructurada. La reparación se rechaza (`[SQL REPAIR REJECTED]`) si:
  - un criterio pierde comparaciones;
  - una comparación queda sin operando;
  - una comparación pasa a ser una comprobación de nulos.
- **Prompt de generación y reparación.** El prompt explica las tres
  procedencias con una regla general, sin proyectos, columnas ni preguntas.

El léxico es del idioma, no de proyectos, columnas ni claves de criterio. El
caso de facturas de Atlas aparece únicamente en las pruebas.

## Archivos

- `backend/app/models/sql_models.py` (`SQLValueDerivation` y los campos
  `value_source` y `derivation`)
- `backend/app/services/structured_sql_service.py`
- `backend/app/services/sql_service.py`
- `backend/app/services/text_to_sql_service.py` (regla añadida a
  `SYSTEM_PROMPT`)
- `verificar_valores_semanticos.py` (nueva hoja de la cadena)
- `CLAUDE.md`

## Pruebas (servicios simulados)

- **Expresiones semánticas:** negativo, positivo, no negativo, no positivo,
  "igual a cero" y "mayor que cero" compilan a su predicado. El detector
  reconoce las negaciones y la ambigüedad.
- **Cantidades literales:**
  - Las cifras escritas siguen siendo literales.
  - Las cifras distintas o ausentes se rechazan.
  - El primer intento del log (0 literal sin derivación) sigue rechazado.
- **Constantes injustificadas.** Se rechazan:
  - un valor distinto de 0, varios valores o un valor no numérico;
  - un operador que no corresponde al significado;
  - una cita que no está en la statement o que no expresa el significado;
  - una expresión negada o ambigua;
  - una columna de texto o un criterio documental;
  - procedencias incoherentes.
- **Reparación:** se ejecuta el `SQLService.ask` real con la generación del
  log.
  - La reparación del log (operando eliminado) se rechaza sin ejecutar nada.
  - La sustitución por `IS NOT NULL` se rechaza.
  - La reparación con la constante derivada se ejecuta.
- **Integrada:** la pregunta reportada pasa por el orquestador, `SQLService`
  (con la generación fallida del log y una reparación válida), el validador
  SQL y el `execute_read_only_sql` real con cursor simulado vacío, hasta la
  síntesis. Se comprueba:
  - el SQL ejecutado contiene `("total_amount" < '0')`;
  - `empty_result=true`;
  - `result_summary` es `0/0/false` y coherente;
  - hay una línea `[RESULT SIZE]`;
  - `evidence_sufficient=true`;
  - no aparece el bloque de límite.

**Simulado:** el LLM, incluida la validación semántica `validate_sql_operation`,
y la conexión a PostgreSQL.

Último resultado: 610 pruebas correctas en la cadena completa y en todas las
clases (594 previas más 16 nuevas).

## Qué depende del modelo

- **Que use `value_source=derived` con una cita válida.** Si no lo hace, la
  compilación falla con un mensaje que lo indica, y la reparación no puede
  quitar el operando.
- **La validación semántica posterior del SQL** sigue siendo un LLM.
