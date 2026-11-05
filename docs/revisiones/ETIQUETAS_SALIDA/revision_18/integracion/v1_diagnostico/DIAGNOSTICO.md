# V1 (E6 en el backend integrado): diagnóstico del intérprete del estado y cambio mínimo propuesto

Fecha: 2026-11-05. Revisión offline de las peticiones y respuestas grabadas en `../ejecucion/salida/V1_e6_extraccion/`
(`entradas.jsonl` y `llamadas.jsonl`, llamadas `AnalysisChange` 2 y 3). Sin llamadas. **No implementado.**

## 1. Qué recibió y qué devolvió el intérprete

| | Contenido |
|---|---|
| **Petición inicial** | `STATE_SYSTEM_PROMPT` (20 638 caracteres); los datos (`active_analysis` nulo, `sql_capabilities` de cobalto, `documentary_context`); `current_question` = **el fragmento completo de E6**, que es el único paso SQL del plan (`step_2`, que depende de `rag_search`) |
| **1.ª respuesta** | **Dos ámbitos ejecutados**: `scope_1` sobre `support.cases` (`population`, `priority`, `sla_rule`) y `scope_2` sobre `support.agents` (`population` «Agentes asignados a casos de soporte de Cobalto.», con la cita «por cada agente asignado»; `agent_display`, `kind=output`). `execute_scope_ids = [scope_1, scope_2]` |
| **Rechazo enviado a la corrección** | **Solo la barrera léxica:** «Palabras no acreditadas: asignados, soporte», además de las reglas genéricas de citas y de modo |
| **2.ª respuesta (corrección)** | Corrige las palabras: `population` de `scope_1` = «Casos de Cobalto.» y retira la `population` de `scope_2`. Pero **mantiene `scope_2`**, solo con `agent_display` (`output`), y los dos ámbitos en ejecución |
| **Revisor del estado** | `valid=true` |
| **Orquestador** (`_prepare_sql_steps`, después de `resolve`) | «Este paso necesita exactamente una población SQL», así que el paso queda `analysis_preparation_failed` **sin ninguna corrección** |

En las 23 respuestas `AnalysisChange` grabadas en la revisión 18, solo estas dos tienen `execute_scope_ids != 1`.

## 2. ¿Explican el contrato y la corrección la regla? No

1. **El contrato empuja en sentido contrario.**
   - `STATE_SYSTEM_PROMPT` dice: «**Separa dominios o entidades diferentes en scopes diferentes**» y «En consultas
     combinadas, **descompón primero la solicitud en subconsultas según la entidad**».
   - Dice que un scope «representa una población SQL», pero **en ningún sitio dice que esta llamada corresponde a un
     único paso SQL y debe devolver exactamente un scope en ejecución**.
   - Tampoco dice que un atributo de otra entidad que solo se muestra (el nombre del agente, «Sin asignar») sea
     salida del ámbito base y no un ámbito propio.
   - Sí dice que agrupar «por agente» y etiquetar los nulos es salida y no pertenencia, pero lo dice dentro de un
     ámbito y no aclara que la entidad relacionada no deba tener su propio ámbito.
2. **La regla de una población no llega al intérprete.** La comprueba el orquestador **después** de `resolve`, fuera
   del bucle de corrección. Este tipo de fallo recibe **cero** correcciones, frente al principio de una corrección
   por tipo de fallo.
3. **La corrección única solo describe el defecto léxico.** La barrera léxica lanza el primer error de
   `merge_analysis_change`, así que la corrección no menciona la regla de una población.

**Conclusión:** el contrato es ambiguo en este punto y el bucle de corrección no transmite la regla. El intérprete
(mini) hizo lo que el contrato sugería («separa entidades») y nunca se le dijo lo contrario. No es solo
variabilidad: en E3a el intérprete devolvió un ámbito sin que la regla se le hubiera comunicado.

## 3. Cambio mínimo recomendado (sin fusión automática)

**Principio.** El backend **no fusiona ámbitos** ni convierte nada por su cuenta. El planificador ya fijó el límite
del paso: un paso SQL es una consulta. El cambio **comunica la regla en la corrección existente** y **acepta la
corrección del intérprete solo si es inequívoca**. Ante ambigüedad, se conserva el bloqueo.

**A. Regla dentro del bucle de corrección** (`AnalysisStateService.resolve`, la única persona que llama es
`_prepare_sql_steps`, un paso cada vez):
- si la propuesta no tiene exactamente un scope en `execute_scope_ids` (`mode` distinto de `clarify`), se añade al
  error de ese intento, junto a cualquier otro como el léxico, un mensaje genérico, de modo que la **única**
  corrección recibe todos los defectos:
  > «Este paso SQL necesita exactamente una población (un único scope en execute_scope_ids): las consultas
  > independientes ya están en pasos distintos. Si otra entidad solo aporta atributos que se muestran de los
  > registros de la población (nombre, etiqueta, agrupación o etiqueta de nulos), no le crees un scope: exprésalo
  > como kind=output en el scope de la población, con su cita literal. No fusiones poblaciones independientes ni
  > conviertas en salida una población que se pide contar o listar por separado; si la petición necesita varias
  > poblaciones, devuélvelas y el paso se detendrá.»
- **El reintento y el límite de una corrección no cambian.** Si la corrección sigue sin un único scope, se bloquea
  como hoy.

**B. Aceptación determinista de la corrección** que reduce a un ámbito un intento con varios. Solo se acepta, y
pasa a la revisión habitual, si se cumple **todo** lo siguiente; si no, se bloquea:

| # | Condición | Por qué |
|---|---|---|
| G1 | La entidad del ámbito conservado era una de las del intento anterior | no aparece otra población inventada |
| G2 | Cada ámbito retirado **ya tenía en el intento anterior un criterio `kind=output`**. Es la clasificación del propio intérprete, no una inferencia del backend | una población que se pide contar o listar por sí misma no tiene salida propia y no puede desaparecer |
| G3 | Cada ámbito retirado **no tenía criterios de pertenencia** además de `population` | un filtro sobre la entidad relacionada cambiaría la selección; el contrato ya lo prohíbe dentro de otra población |
| G4 | La entidad de cada ámbito retirado tiene una **clave foránea acreditada directa** con la entidad conservada (`foreign_keys` del esquema introspeccionado, en cualquier dirección) | sin relación acreditada, sus atributos no pueden ser salida de esa población |
| G5 | Cada cita de los criterios retirados queda **dentro del tramo literal** de alguna cita de un criterio del ámbito conservado (pertenencia o salida) | nada de lo pedido desaparece en silencio |

**Lo que no cambia:**
- la barrera del orquestador, que se conserva como defensa;
- el prompt;
- la revisión;
- el número de correcciones.

**Las peticiones de todos los casos aprobados quedan idénticas:** el mensaje solo se añade cuando ya hay un
rechazo con varios ámbitos.

**Cuándo es inequívoco.** Con V1 corregido como pide el mensaje, la normalización es inequívoca:
- se conserva `scope_1` (`support.cases`), que estaba en el intento anterior (G1);
- `scope_2` tenía `agent_display` (`output`) (G2) y, salvo su `population`, ningún otro criterio de pertenencia
  (G3);
- `support.cases.assigned_agent_id → support.agents.agent_id` está acreditada (G4);
- «Muestra el nombre del agente… «Sin asignar».» y «por cada agente asignado» pasan como `output` del ámbito
  conservado (G5).

## 4. Contraejemplos (pruebas previstas, sin LLM)

| Caso | Intérprete simulado | Resultado esperado |
|---|---|---|
| V1 grabado, tal cual | 1.ª y 2.ª respuestas grabadas | la 1.ª petición es **idéntica a la grabada**; la corrección incluye el error léxico **y** la regla; con la 2.ª respuesta grabada (dos ámbitos), **bloqueo** como hoy, con 2 llamadas |
| V1 corregido | 2.ª respuesta con un único ámbito sobre `support.cases` y `agent_display` como salida | pasa G1-G5, revisión y preparación |
| **Consultas independientes** en pasos distintos (el planificador separa «¿cuántos casos HIGH hay?» y «¿cuántos agentes hay?») | un ámbito por paso | sin cambios: ningún mensaje nuevo ni corrección extra |
| **Dos poblaciones en un mismo paso** («¿cuántos casos HIGH hay y cuántos agentes tiene Cobalto?») | la corrección mantiene los dos | **bloqueo** |
| Lo mismo | la corrección retira `support.agents`, que **no tenía salida** | **bloqueo** (G2) |
| **Varias poblaciones posibles** («facturas con intentos de procesamiento fallidos»: `invoices` o `processing_attempts`) | la corrección conserva una y retira la otra, que tenía un filtro («fallidos») | **bloqueo** (G3) |
| **Entidades sin relación acreditada** (esquema de prueba sin la clave foránea) | la corrección retira la entidad sin relación | **bloqueo** (G4) |
| Salida perdida | la corrección retira el ámbito y no expresa su cita como salida | **bloqueo** (G5) |
| Ámbito conservado inventado | la corrección conserva una entidad que no estaba | **bloqueo** (G1) |
| Petición con un ámbito desde el inicio (E3a, E3b, C1-C5b grabados) | — | peticiones idénticas; ningún mensaje nuevo |

Además: mutantes de cada condición G1-G5 y de la regla A, y la regresión completa.

## 5. Límites

- **Depende de que el intérprete siga la corrección.** Si mantiene dos ámbitos, el paso sigue bloqueado: fallo
  controlado, sin cifras.
- **G2 se apoya en la clasificación `kind=output` del propio intérprete.** No la verifica semánticamente: la
  revisión del estado y la de la operación SQL siguen siendo las comprobaciones semánticas.
- **No se cambia el prompt.** Aclarar «Separa entidades diferentes…» en el contrato reduciría la causa raíz, pero
  cambiaría todas las peticiones del estado. Se deja como decisión aparte.

**Validación posterior, si se aprueba el cambio:** pruebas sin red y, solo con tu autorización, una repetición de
V1 + V2 por `validar_integrado.py` (≈ 1,0 USD, tope 3,00), para ejercitar también la caché de reglas.
