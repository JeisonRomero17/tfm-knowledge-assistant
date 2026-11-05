# E3 (2.ª ejecución, 2026-11-01, `congelado_2`): resultado y diagnóstico

Autorización: E3a ≤ 40 llamadas y 3,00 USD; E3b ≤ 15 y 1,00 USD solo si E3a pasa todo; total ≤ 55 y 4,00 USD;
Sol medium en generación, reparación, extracción y comprobación; demás modelos y parámetros congelados; sin
reintentos ni repeticiones (solo la reparación de producción). Sin cambios de código ni criterios. Evidencia:
`salida/e3a/` y `salida/e3b/` (entradas, respuestas completas sin claves, log, respuesta, contraste).

## Resultado: E3a pasa; E3b no pasa

| | E3a | E3b |
|---|---|---|
| Llamadas | 17 (7 Sol, 10 mini) | 6 (1 Sol, 5 mini) |
| Coste | 0,4721 USD | 0,0507 USD |
| Tiempo | 194 s | 34 s |
| Resultado | **pasa los 14 criterios** | **no pasa** (2 de 6 criterios) |

Total: 23 llamadas, **0,5228 USD**.

### E3a (pregunta E6): todos los criterios

Sin error; `success`; sin paso fallido ni error parcial; **SQL ejecutado**; reglas extraídas automáticamente al
primer intento (295216 «Gestión de solicitudes» 12 reglas, 524330 31, 98518 8); última comprobación documental sin
errores; **datos actuales iguales a la referencia; matriz 30/30 en UTC y America/Lima; los 15 contraejemplos de
E2; complementos 7/7 e identidad conservada en ambas zonas**; la respuesta contiene cada fila. Escrituras: 1 turno
capturado en memoria.

Recorrido: el **primer candidato** quedó con 0 errores del SQL y 7 de la revisión («indeterminada»: la exclusión de
fechas ausentes, inconsistentes y estados sin regla depende del NULL residual de un CASE cuya propagación no está
verificada) → **una reparación** (recibió esos motivos bajo «Revisión no concluyente… no cambies código correcto
para atenderlos») → candidato aceptado (0 y 0) y ejecutado. Sobre el primer candidato no se puede afirmar más: el
contraste de solo lectura lo marca «incorrecto» por la forma de su salida (proyecta además `assigned_agent_id`,
que la herramienta toma por el recuento) y los contraejemplos no son evaluables con esa forma; no prueba que sus
cifras fueran erróneas.

### E3b (pregunta sin documentación): diagnóstico

1. **Plan de salida** (gpt-5.4-mini, `AuthorizedOutputPlan`): interpretó «por estado» como un campo de salida
   (`support.cases.status`) y **no declaró `group_by` como no soportado** (`unsupported_features: []`). En E3a, el
   mismo paso sí lo declaró.
2. Con ese plan, producción eligió el **modo estructurado** (`[SQL GENERATION MODE] structured`), que no admite
   agrupaciones.
3. **Generador** (Sol medium): respondió `answerable=false`, «el modo exigido (structured) no admite
   agrupaciones. Para responder fielmente se necesita habilitar el modo SQL y utilizar GROUP BY».
4. Producción trata `not_answerable` como resultado, no como error de validación: **no hay reparación**. El paso
   termina `success` sin SQL ni filas y la síntesis dice que no puede responder, **sin inventar cifras**.

Clasificación: error del modelo en el plan de salida (mini) y una debilidad de diseño demostrada. La elección del
modo depende solo de que el modelo declare las características no soportadas; ninguna comprobación determinista
contrasta esa declaración con los campos pedidos (un recuento con un campo de salida no agregado implica agrupación).
El generador actuó correctamente con el contrato que recibió.

## Qué queda validado y qué no

**Validado una vez, con estos datos, en el flujo de consulta:** la pregunta E6 completa con Sol en
generación y reparación. Incluye la extracción automática, la comprobación por regla, la reparación con revisión no
concluyente comunicada como tal, la ejecución, el SQL ejecutado igual que la referencia independiente (datos, matriz
en dos zonas, contraejemplos, complementos, identidad) y la respuesta por fila.

**No validado:** la pregunta sin documentación (E3b) y la robustez frente a la variabilidad, que no se ha
medido (una ejecución).

**Pendiente en cualquier caso:** la ingesta y la persistencia de estructuras y reglas (sincronización, tablas,
migración, caché entre peticiones; E3 usó un almacén en memoria), E4, la integración y el frontend.

## Opciones para E3b (no aplicadas; requieren tu decisión)

1. **Comprobación determinista** (genérica, sin reglas de dominio): si el plan pide un recuento u otra agregación
   y además un campo de salida no agregado, la agrupación es necesaria aunque el modelo no la declare, y se usa el
   modo SQL. Cambio de producción con pruebas y controles negativos.
2. Hacer configurable también el modelo del plan de salida (hoy mini) y probarlo sobre la petición grabada, igual
   que en la comparación anterior.
3. Tratar como reparable el `answerable=false` motivado por el modo exigido. Añade una llamada y cambia el
   comportamiento ante preguntas realmente no respondibles; no se recomienda sin 1.

Gasto real acumulado: 8,51 + 0,52 = **9,03 USD**. E4, la integración y la base activa o Confluence sin cambios.
