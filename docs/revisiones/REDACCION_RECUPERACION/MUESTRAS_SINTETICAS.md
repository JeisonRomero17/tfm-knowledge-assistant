# Muestras sintéticas de respuestas compuestas

Generadas con el código real de composición y el LLM simulado. El contenido
es sintético: no son datos de negocio ni respuestas del modelo real.

## 1. Resultado incompleto de una herramienta

- Pregunta: Lista todos los registros.
- evidence_sufficient: False; causas: ['unresolved_operation', 'retrieval_limit']
- Llamadas: síntesis 1, revisión 1

```text
**Resultados limitados o no confirmados**

- **PostgreSQL · demo:** la herramienta recuperó solo las primeras 100 filas del resultado; el total no se calculó.

Registros: identificadores del 1 al 100.

**Respuesta incompleta**

- La operación solicitada necesita el resultado completo de la consulta y la recuperación fue parcial.
```

## 2. Falta de información documental

- Pregunta: ¿Qué umbral se aplica?
- evidence_sufficient: False; causas: ['unresolved_operation']
- Llamadas: síntesis 1, revisión 0

```text
La documentación recuperada no define el umbral solicitado.
```

## 3. Petición mixta

- Pregunta: Lista todos los registros y dime qué umbral documentado se aplica.
- evidence_sufficient: False; causas: ['unresolved_operation', 'retrieval_limit']
- Llamadas: síntesis 1, revisión 1

```text
**Resultados limitados o no confirmados**

- **PostgreSQL · demo:** la herramienta recuperó solo las primeras 100 filas del resultado; el total no se calculó.

Registros: identificadores del 1 al 100. La documentación recuperada no define el umbral solicitado.

**Respuesta incompleta**

- La operación solicitada necesita el resultado completo de la consulta y la recuperación fue parcial.
```
