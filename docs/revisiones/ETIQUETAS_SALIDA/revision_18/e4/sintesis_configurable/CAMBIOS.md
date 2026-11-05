# Modelo y esfuerzo de síntesis configurables (sin llamadas)

Fecha: 2026-11-03. Cambio en prototype_r18, sin integrar. Diff: `CAMBIOS.diff`. Bases en `base/`: las de
`llm_config.py`, `synthesis_service.py` y `repetir_c5.py` coinciden por sha256 con `../seguimiento_c5b/congelado_r2`.
Motivo: la comparación `../comparacion_sintesis/ejecucion/RESULTADO.md`.

## Cambio (mismo patrón que `sql_generation`)

**`llm_config`** tiene una etapa nueva, `synthesis`, que se lee de `SYNTHESIS_MODEL` y `SYNTHESIS_EFFORT` en el
entorno del proceso.
- **Por defecto:** gpt-5.4-mini sin `reasoning`. Las peticiones son las mismas que antes.
- **Esfuerzo no válido:** da error.

**`synthesis_service`:** solo la generación inicial de la síntesis y su **única** corrección usan
`request_options("synthesis")`. El revisor de afirmaciones de recuperación conserva su modelo (`SYNTHESIS_MODEL`,
mini), igual que los revisores SQL conservaron el suyo al hacer configurable la generación.

**Sin cambios:**
- prompts, contrato (`SynthesisGeneration`), validaciones y número de correcciones;
- sin reutilización de declaraciones;
- sin límite de salida en producción. En las pruebas reales, la guarda fija 32 000 tokens para Sol, como en E3.

**Validación preparada.** `repetir_c5.py` aplica `SYNTHESIS_ENV = {SYNTHESIS_MODEL: gpt-6.1-sol, SYNTHESIS_EFFORT:
medium}` solo durante cada turno. El resto de modelos sigue como en `comprobar_e3.ENV`, y `comprobar_e3` y
`comprobar_e4` no se modifican. Producción conserva mini por defecto.

## Pruebas

**`verificar_reglas_automaticas.py`, `ReglasModeloSintesisTests` (3).** Usan la evidencia y las respuestas grabadas
de la 2.ª secuencia:
- **Por defecto:** las dos peticiones de síntesis (inicial y corrección) son **idénticas a las grabadas**: mini, sin
  `reasoning`.
- **Con Sol medium:** en las dos llamadas de síntesis solo cambian `model` y `reasoning`; `instructions`, `input` y
  `text_format` son iguales. El revisor de recuperación queda **idéntico** (mini) y sigue habiendo una sola
  corrección.
- **Esfuerzo no válido:** da error. Sin configuración: `{'model': 'gpt-5.4-mini'}`.

**`../seguimiento_c5b/prueba_c5_offline.py` (5).**
- Ajuste justificado: `models_env` es ahora `comprobar_e3.ENV` más la síntesis en Sol medium.
- Nueva comprobación: cada turno ve Sol medium en la síntesis y en la generación SQL, y el entorno no queda
  modificado fuera de la secuencia.

**Mutantes: 3/3 detectados por su prueba** (`mutantes_resultado.txt`, uno por invocación):
- síntesis inicial con modelo fijo;
- corrección con modelo fijo;
- revisor con el modelo de síntesis.

**Regresión:** 1270 pruebas, 1233 aprobadas, 37 archivadas, 0 fallidas. `prueba_c5_offline.py` 5/5.

## E3a, E3b y E4

Con la configuración por defecto sus peticiones de síntesis no cambian. La prueba de síntesis de E3a, idéntica
byte a byte, sigue pasando.
