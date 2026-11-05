# R2: criterio común de cita literal, con políticas explícitas

Estado: corregido y probado localmente. Sin validación real; las citas
reales las producen modelos.

## Diagnóstico: comprobaciones encontradas

| # | Dónde | Cita → fuente | Garantía que debe conservar | Antes |
|---|---|---|---|---|
| A1 | `orchestrator_service.normalize_user_fragment` | Fragmento SQL del Planner → pregunta | Tramo literal del usuario; se devuelve su texto | Exacta; `¿…?`; mayúsculas solo con tramo único. **Sin tolerancia a espacios.** |
| A2 | `analysis_state_service.normalize_evidence_quote` | Cita de un criterio → pregunta | Criterio respaldado por el texto del usuario | Exacta; un par de comillas. **Sin espacios ni mayúsculas.** |
| A3 | `bind_analysis_criteria` | Cita de salida (orden, límite) → consulta del paso | La salida llega a SQL por la consulta | **Exacta**, sin tolerancia alguna |
| A4 | `conversation_scope_review_service._literal_quote` | Citas de la revisión → mensaje y alias | Decisión basada en el mensaje | Espacios, **mayúsculas**, comillas anidadas |
| A5 | `review_free_text_clarification` | Citas → respuesta actual o contexto previo | Al menos una cita del mensaje actual | Espacios, comillas, cadena JSON. **Sin mayúsculas.** |
| A6 | `SynthesisService._generation_issues` | `request_quote` → pregunta | Operaciones pedidas literalmente | Espacios y **mayúsculas**. **Sin comillas.** |
| A7 | `plan_requested_output` | `request_quote` de un campo → pregunta | Campos pedidos literalmente | Espacios y **mayúsculas**. **Sin comillas.** |
| A8 | `validate_derived_constant` | `expression_quote` → statement del criterio | Constante expresada en el criterio | Espacios y **mayúsculas** |
| B1 | `has_documentary_quote` (revisores SQL y valores documentales) | Cita → textos documentales recuperados | Valor respaldado por el documento | Espacios, comillas, JSON y escapes. Distingue mayúsculas. |
| C1 | `_review_retrieval_assertions` | Cita del revisor → cuerpo de la síntesis | Localización exacta en el cuerpo | Espacios. Distingue mayúsculas. |
| D1 | `sql_fragment_matches` | Fragmento → SQL | Mismos lexemas SQL | Lexemas exactos; solo cambian los espacios entre ellos |

Fuera del alcance de R2, porque no son citas: `normalize_label` de Monday
(comparación de etiquetas) y la normalización del texto de Confluence.

### Inconsistencias demostradas

Ocho comprobaciones (A1 a A8) citan el mismo tipo de evidencia, el texto del
usuario, con cuatro criterios distintos:

- una cita con un espacio doble o un salto de línea pasaba A4 a A8 y fallaba
  A1, A2 y A3;
- una cita con otras mayúsculas pasaba A4, A6, A7 y A8 y fallaba A2, A3 y A5;
- una cita entre comillas pasaba A2, A4 y A5 y fallaba A1, A6 y A7.

Ninguna comprobación, tampoco B1, impedía citar una cifra dentro de un número
mayor: "4 horas" se aceptaba como cita de "24 horas" y "1.5" de "1.50". Eso
cambia un valor significativo.

`reproduccion_antes.txt`: con las comprobaciones previas fallan 23 casos y
hay 2 errores en las comprobaciones reales. Las del módulo común ya pasaban.

## Corrección

**`backend/app/services/literal_quote_service.py`.** Una sola lógica:

- cada palabra de la cita (con su puntuación) debe aparecer en el mismo orden
  en la fuente, separada por cualquier espacio;
- una cifra en un extremo no puede continuar un número de la fuente;
- acentos, puntuación interior y orden se comparan sin cambios.

Hay tres políticas explícitas:

| Política | Uso | Mayúsculas | Comillas y JSON | `¿…?` | Escapes `\n` |
|---|---|---|---|---|---|
| `USER_TEXT` | A1 a A8 | Se toleran; si el tramo es ambiguo no se elige | Sí | Sí | No |
| `DOCUMENT` | B1 | **Se distinguen** (códigos como P1) | Sí | No | Sí |
| `MODEL_TEXT` | C1 | **Se distinguen** | No | No | No |

- **SQL (D1):** no usa el módulo. `sql_fragment_matches` sigue comparando
  lexemas exactos, porque dentro de literales e identificadores entre
  comillas un cambio de mayúsculas o espacios altera el significado.
- **Valor conservado:** `find_literal` devuelve el **tramo exacto de la
  fuente**. Lo usan A1, A2 y el registro de citas actuales de A5, de modo que
  lo que se guarda es el texto del usuario, no la versión del modelo. Si el
  tramo solo coincide sin distinguir mayúsculas y hay varios distintos,
  devuelve `None`: no se elige uno.
- **Llamadores:** las comprobaciones conservan su nombre, su ubicación y su
  mensaje de error. Solo delegan en su política.

## Pruebas (`verificar_citas_literales.py`, nueva hoja; 13 pruebas con subcasos)

**Real:**

- el módulo común;
- cada comprobación del backend.

**Simulado:**

- las respuestas LLM que reciben A5 (revisión de aclaración), A7 (plan de
  salida) y C1 (revisor de recuperación).

**Grupos de pruebas:**

- **Políticas del módulo:**
  - aceptación de presentación (espacios, salto de línea, mayúsculas,
    comillas, `¿…?`);
  - rechazo de paráfrasis (otra palabra, orden, acento, puntuación, número
    truncado o ampliado, cita vacía);
  - tramo exacto devuelto;
  - ambigüedad de mayúsculas;
  - límites numéricos (`4` en `24`, `1.5` en `1.50` y `11.5`, `5` en
    `5,5`);
  - política documental (distingue mayúsculas; escapes y JSON);
  - política del modelo (solo espacios).
- **Consistencia:** la misma matriz de 6 aceptaciones y 8 rechazos pasa por
  A1, A2, A4, A5, A6 y A7 reales, con la misma decisión en todas.
  - A1 y A2 devuelven el tramo del usuario.
  - A3, con `bind_analysis_criteria` real: acepta la consulta del paso con
    otras mayúsculas o saltos de línea; rechaza "las tres facturas" y "las
    13 facturas".
  - A8: acepta mayúsculas y espacios; rechaza paráfrasis.
- **Otras políticas:**
  - B1 distingue mayúsculas y rechaza "4 horas" dentro de "24 horas";
  - D1 sigue exigiendo lexemas exactos, también en literales e identificadores
    entre comillas;
  - C1 sigue distinguiendo mayúsculas.

**Resultados:**

- antes: 23 fallos y 2 errores;
- después: 13 de 13;
- regresión acumulada: 861 de 861, en la cadena y en todas las clases
  (`regresion.txt`). Ninguna prueba anterior dependía de los criterios
  divergentes.

Diff aislado: `CITAS_LITERALES.diff` (680 líneas, 9 archivos).

## Límites

- **Un literal no es un respaldo semántico:** que una cita sea literal no
  prueba que respalde la afirmación o el criterio.
- **Coincidencia de subcadena dentro de palabras:** se conserva como antes,
  salvo en los extremos numéricos. "alta" sigue siendo una cita literal de
  "altamente". Una frontera de palabra general podría rechazar citas
  legítimas y no se introdujo sin evidencia de fallo.
- **Ambigüedad de mayúsculas:** en las comprobaciones booleanas (A3 a A8)
  basta con que la cita exista en alguna forma. Solo las que conservan el
  valor (A1, A2, A5) exigen un tramo único.
- **Sin validación real.**
- **D13 no se modificó** (siguiente punto prioritario).
