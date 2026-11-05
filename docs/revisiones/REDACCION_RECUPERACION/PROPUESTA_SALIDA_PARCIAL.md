# Propuesta: respuesta parcial verificada cuando se rechaza el cuerpo

Estado: **aprobada e implementada** (ver `README.md`, sección "Salida parcial verificada").

## Por qué

En la ronda real 5 (diagnóstico local), el generador incumplió el contrato en
los dos intentos:

- redactó la recuperación ("está truncado", "solo muestra 1 al 100");
- después la disfrazó de falta de información ("falta el listado completo") y
  afirmó "no acredita que sea exhaustiva", lo que contradice `truncated=true`.

El revisor no dio falsos positivos. Con el diseño actual, la petición termina
en error. La ejecución y los metadatos verificados son correctos, pero el
usuario no recibe nada.

## Cuándo se aplica

**Solo** cuando la síntesis se rechaza tras la corrección y todos los defectos
que quedan son `retrieval_assertion_in_body`. Es decir, el cuerpo repite o
contradice hechos de recuperación que el backend ya conoce con certeza.

**No se aplica, y se mantiene el error actual `synthesis_validation_error`:**

| Situación | Por qué no |
|---|---|
| Referencias inválidas o ausentes, operaciones mal declaradas, valores sin respaldo | el problema es de validación de los datos de la respuesta |
| Fallo del revisor (excepción, estructura inválida o cita no literal) | no se pudo validar |
| Error del proveedor (`APIError`) | se clasifica como hasta ahora |
| Pasos fallidos, no autorizados o no respondibles | se siguen informando como hoy ("Información pendiente", `partial_tool_failure`) |

## Encaje en `status` y `error`

Sin campos públicos nuevos. Se sigue el precedente de `partial_tool_failure`
(`status=success` con `error` informativo):

- **`status`:** `success`. Hay contenido verificado que mostrar; el error
  explica qué falta.
- **`error`:** `{"type": "partial_synthesis", "message": "No se pudo completar
  la respuesta solicitada; se muestran solo los hechos verificados de la
  consulta.", "details": [{"code": "retrieval_assertion_in_body"}]}`.
  - Si además hubo pasos fallidos, la orquestación ya devuelve
    `partial_tool_failure` con sus detalles. Se propone conservar ese tipo y
    añadir el detalle `partial_synthesis`, para no ocultar el fallo de
    ejecución.
- **`evidence_sufficient`:** siempre `false`.
- **Causas internas:** se calculan en modo conservador, sin usar las
  operaciones del cuerpo rechazado: se exige el resultado completo de todas
  las consultas. Así salen solo de metadatos del backend (`retrieval_limit`,
  `completeness_unconfirmed`, `unanswerable_part`, `failed_step`), más
  `synthesis_withheld`.
- **Continuidad (`context_reliable`):** decisión abierta, ver abajo.

## Contenido que se publica

Solo texto del backend, en este orden:

1. **Frase de apertura fija:** "No se pudo completar la respuesta solicitada.
   El texto generado no superó la validación y no se muestra; a continuación
   se indican solo los hechos verificados de la consulta."
2. **El bloque "Resultados limitados o no confirmados"**, generado desde
   `result_size`.
3. **"Respuesta incompleta",** con frases de causas verificadas.
4. **"Criterios aplicados".**
5. **"Información pendiente",** si hubo pasos fallidos (lo añade el
   orquestador).

**No se publica:**

- el cuerpo rechazado;
- ninguna frase del modelo;
- ningún listado de registros. No se afirma haber entregado un listado: la
  apertura dice explícitamente que solo se muestran hechos de la consulta.

**Fuentes.** Se publican las evidencias de las consultas cuyos hechos aparecen
publicados, es decir, las consultas de Monday o SQL con éxito que alimentan
el bloque de hechos. No se usan las citas del cuerpo rechazado.

## Decisiones abiertas

1. **Continuidad.** Se propone `context_reliable=true` si no hubo pasos
   fallidos, porque la población y los filtros ejecutados son válidos y
   permitirían el seguimiento "¿Y cuántos hay en total?". Alternativa:
   `false`, por haber un rechazo de validación de la síntesis.
2. **Ámbito.** Se propone limitarla a `retrieval_assertion_in_body`.
   Ampliarla a otros defectos ocultaría validaciones de datos, así que no se
   recomienda.

## Pruebas propuestas (simuladas)

1. **Rechazo por afirmaciones de recuperación:**
   - `status=success`, `error.type=partial_synthesis` y
     `evidence_sufficient=false`;
   - la apertura fija y el bloque de hechos aparecen una vez;
   - ninguna frase del cuerpo rechazado aparece en la respuesta (usando los
     cuerpos sintéticos y los reales de la ronda 5 como datos de prueba).
2. **No afirma un listado:** la respuesta no contiene enumeraciones de
   registros ni verbos de entrega como "se listaron" o "estos son".
3. **Fuentes:** coinciden con las consultas cuyos hechos se publican; con
   solo RAG no hay salida parcial.
4. **Causas conservadoras:** salen de metadatos aunque el cuerpo rechazado
   declarara otras operaciones.
5. **Sin salida parcial:**
   - referencias inválidas, valores sin respaldo y fallo del revisor
     mantienen `synthesis_validation_error` y `status=failed`;
   - `APIError` se propaga.
6. **Fallos de ejecución visibles:** con un paso fallido se conservan
   "Información pendiente" y `partial_tool_failure`, con el detalle
   `partial_synthesis`.
7. **Continuidad:** según la decisión 1; con `true`, el seguimiento conserva
   la población y el `COUNT` propio.
8. **API:** `QueryResponse` sin campos nuevos, y `error` validado por el
   modelo actual.
9. **Diagnóstico:** `[SYNTHESIS FALLBACK]` registra solo códigos, sin el
   cuerpo; el diagnóstico local opcional sigue desactivado por defecto.
10. **Reglas:** sin ejemplos de negocio en los textos fijos.
