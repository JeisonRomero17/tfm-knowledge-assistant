# E3 — ejecución única (2026-11-01): resultado y diagnóstico

Autorización: E3a ≤ 40 llamadas y 3,00 USD; E3b ≤ 15 y 1,00 USD solo si E3a pasa todo; total ≤ 55 y 4,00 USD;
sin reintentos ni repeticiones (solo la reparación de producción). Sin cambios de código ni criterios.
Evidencia: `salida/e3a/` (entradas, respuestas completas sin claves, log, respuesta del orquestador, candidatos)
y `salida/e3a/diagnostico/` (contraste en solo lectura de los dos candidatos rechazados).

## Resultado: E3a no pasa; E3b no ejecutada

E3a: **16 llamadas** (11 gpt-5.4-mini, 5 gpt-6.1-sol), **0,3401 USD**, 163 s. Sin error del proceso; respuesta
`success` con `partial_tool_failure`: el paso SQL falló tras la única reparación y **no se ejecutó ningún SQL**.
E3b: no ejecutada (regla de parada). Escrituras: 1 turno capturado en memoria; ninguna consulta pendiente.

| Criterio E3a | |
|---|---|
| sin error del proceso / estado success | sí / sí |
| sin paso fallido / sin error parcial | **no** / **no** |
| SQL ejecutado (y por tanto contraste del SQL ejecutado, complementos, respuesta por fila) | **no** |
| reglas extraídas automáticamente | sí: 524322 (16 reglas), 524330 (31), 98518 (8), las tres al primer intento y válidas |
| última comprobación documental aceptada | **no** (1 error del SQL, 0 de la revisión) |
| sin escritura en la base | sí |

## Diagnóstico: fallo de la generación y de la única reparación, no de la comprobación

**Candidato 1 (generación).** Sin `AT TIME ZONE` ni `timezone()`; no excluye los cerrados con cierre o creación
posteriores al instante de referencia; reutiliza la etiqueta «Sin asignar» en GROUP BY. La barrera de CASE y la
comprobación por regla lo rechazaron con 5 negaciones vinculadas (b8.i5, b12 zona horaria, b16.i2, b16.i3, b21) y
0 errores de la revisión.

**Reparación (candidato 2).** Recibió todos los defectos (barrera y documentales, con sus motivos). Corrigió la
etiqueta y las inconsistencias, pero **no aplicó UTC**; la comprobación lo rechazó con 1 negación vinculada (b12:
«las fechas sin zona se comparan o restan con CURRENT_TIMESTAMP sin interpretarlas en UTC… el ejecutor no fija
la zona»). Sin más reparaciones: el paso falla.

**Los rechazos eran correctos** (`diagnostico/contraste_candidatos.json`, lectura independiente v6, solo lectura):

| | Datos actuales | Matriz UTC | Matriz America/Lima | Contraejemplos E2 en desacuerdo |
|---|---|---|---|---|
| candidato 1 | iguales | 27/30 (E17, E18, L4) | 24/30 | C1, C2, C3, C4, X_cierre_posterior |
| candidato 2 | iguales | 30/30 | **23/30** (E1, E3, E4, E6, E7, E25, L1) | C1, C2, C3, C4, C5 |

Ambos dan el resultado correcto con los datos actuales solo porque la sesión está en UTC; ejecutar cualquiera de
los dos habría dado cifras dependientes de la zona de la sesión. La comprobación documental impidió ejecutar un SQL
incorrecto, sin motivos falsos (6/6 negaciones respaldadas por la matriz o los contraejemplos).

**Síntesis.** Sin cifras inventadas: describió la regla documentada (8 horas, desigualdad estricta, cálculo por
estado, fechas inconsistentes) y añadió «Información pendiente» con la consulta fallida.

## Qué queda validado y qué no

Validado por esta ejecución del flujo de consulta (una vez, con estos datos): catálogo, planificación, RAG,
**extracción automática** de las reglas de las tres páginas de la evidencia (sin listas preparadas; válidas al primer
intento), comprobación por regla con negaciones correctas sobre candidatos reales, la barrera de CASE, la única
reparación con los defectos bien comunicados, el **bloqueo de un SQL incorrecto** y la síntesis parcial sin
valores inventados; aislamiento de escrituras.

No validado: que la generación o la reparación produzcan el SQL correcto (falló la zona horaria), la ejecución, el
contraste del SQL ejecutado, los complementos, la respuesta con cada fila, la pregunta sin documentación (E3b) y E6.
**Pendiente en cualquier caso:** la ingesta y la persistencia de estructuras y reglas (sincronización, tablas,
migración y caché entre peticiones: E3 usó un almacén en memoria), E4, la integración y la prueba desde el frontend.

## Opciones (no aplicadas; requieren tu decisión)

1. Examinar offline, con las entradas grabadas, por qué la reparación ignoró la zona: qué recibió el generador (el
   mensaje sí la incluía) y si el formato de reparación o el prompt le permiten aplicar `AT TIME ZONE` a todas las
   fechas; sin llamadas.
2. La generación y la reparación usan gpt-5.4-mini (fijo en `text_to_sql_service.py`); la comprobación usa Sol. Un
   modelo configurable para generación/reparación sería una decisión tuya (no se ha cambiado para abaratar ni por
   iniciativa propia).
3. Repetir E3 sin cambios mediría solo la variabilidad del generador; no se propone sin antes el punto 1.

Gasto real acumulado: 8,01 + 0,34 = **8,35 USD**. E4 y la integración sin autorizar.
