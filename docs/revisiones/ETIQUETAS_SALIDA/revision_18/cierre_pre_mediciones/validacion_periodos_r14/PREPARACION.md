# Cierre del flujo temporal y validación mínima sobre `referencia_r14` (NO EJECUTADA, sin autorizar)

Fecha: 2026-11-08. Sustituye como preparación vigente a las de r12 y r13. Sus resultados se conservan en `../validacion_periodos_r12/` y `../validacion_periodos_r13/`, y la de r11 en `../validacion_periodos/`.

## Revisión conjunta

Se revisaron la interpretación, el estado de análisis, la corrección única, la compilación, la ejecución, la síntesis y los criterios del arnés. Las referencias se contrastaron con `core/schema_registry.py` y con los datos reales, en solo lectura.

### Defectos del prototipo

| # | Defecto | Origen | Corrección |
|---|---|---|---|
| D1 | Literales como `'yesterday'` aceptados en columnas temporales | r11, real | r12: fechas o instantes explícitos según el tipo |
| D2 | La corrección podía perder el periodo | r11, real | r12: la corrección lo nombra y una guarda detiene el paso |
| D3 | Un periodo sin clave propia solo se detectaba tras la fase de corrección | r12, real | r13: rechazo dentro de `resolve`, con la corrección existente |
| D4 | Una clave cuya cita contenía el periodo lo daba por conservado aunque su `statement` no lo expresara | Revisión | r14: exige el periodo en `statement` y en la cita |
| D5 | Una lectura ambigua («casos abiertos hoy») se resolvía como creación si el intérprete creaba una clave | Revisión | r14: siempre pide aclaración, salvo que la selección ya tenga ese periodo |
| D6 | Un seguimiento que retira el periodo («quita el filtro de ayer») fallaba por no conservarlo | Revisión | r14: el periodo retirado no se exige ni se acredita |
| D7 | «Están cerrados hoy» se leía como hecho fechado por el participio | Revisión | r14: verbo de estado + participio + «hoy» es estado actual; un gerundio («se están creando») no |
| D8 | Un listado con periodo acreditado podía llegar por SQL libre, sin la garantía del tipo | Revisión | r14: no se ejecuta y usa la reparación única; se exceptúa el SQL completo exigido por el backend |
| D9 | Una condición idéntica en dos claves se repetía en el `WHERE` | r13, real (P8) | r14: se emite una sola vez y cada clave conserva su binding |

### Errores del evaluador

| # | Error | Efecto | Corrección |
|---|---|---|---|
| E1 | P8 exigía `status = 'OPEN'` (16) sin contrastarlo con el registro, que define «'Casos abiertos' incluye OPEN e IN_PROGRESS» | P8 falló en r13 con una respuesta correcta | Referencia conforme a la definición registrada |

**Por qué cambia P8 sin relajarse.** La referencia se recalcula de forma independiente (`referencia_p8.txt`): definición leída del registro, y recuento agrupado por estado sobre los datos reales.

| Estado | Casos | En la definición |
|---|---|---|
| `OPEN` | 16 | Sí |
| `IN_PROGRESS` | 16 | Sí |
| `CLOSED` | 8 | No |
| **Referencia** | **32** | |

La forma exigida sigue siendo estricta: solo el conjunto exacto de estados, sin filtro de fecha y **sin tolerar la condición repetida** (se corrigió en el backend, D9). `sin_filtro_temporal` no cambia. El arnés original no se modifica: el cambio está en `validacion_periodos_r14.py`, y el veredicto original de P8 sigue en `../validacion_periodos_r13/RESULTADO.md`.

Los demás criterios se contrastaron con el registro y no cambian: `created_at` es la creación en ambas tablas, `invoice_number` y `status` son el número y el estado de la factura, y `priority` admite `HIGH`.

## Comprobaciones offline

Sin llamadas de pago. Los resultados finales están en `RESULTADO_OFFLINE.md`.

**Secuencias reales reproducidas con sus salidas grabadas:**
- **r11, P2:** periodo en `population`, rechazo y corrección que pierde «ayer»: se detiene sin SQL.
- **r12, P7:** activa la corrección existente; continúa si recupera el periodo y se detiene sin SQL si no.
- **r13, P1 a P8:** cada generación real compila al mismo SQL y a los mismos límites; solo P8 pierde la condición repetida. La fase de estado hace las mismas llamadas, y las correcciones de P1 y P2 se solicitan con el mismo texto.

**También cubiertos:** seguimientos, listados, creación frente a estado actual, aclaración, retirada del periodo, vía tipada, plan válido sin llamadas nuevas y guarda final.

## Evidencia que se reutiliza

| Evidencia | Por qué sigue siendo válida |
|---|---|
| **P1 a P7 (r13)** | Mismas solicitudes al LLM. Las salidas grabadas producen el mismo SQL y los mismos límites. No cambian `sql_executor`, síntesis ni prompts |
| **E3b, C5 y E6** | Sus preguntas no contienen periodos: las rutas nuevas no actúan. Tampoco tienen condiciones repetidas conocidas |

## Validación de pago mínima (solo tras autorización expresa)

**Solo P8**, con su criterio fijado antes de ejecutar.

| | |
|---|---|
| Peticiones | **1** |
| Intentos a OpenAI | **Máximo 20**, contando los reintentos del SDK |
| Tope | **2,00 USD**: el registrador reserva hasta unos 1,54 USD por intento de Sol antes de enviarlo, y un tope menor impediría empezar |
| Esperado | **Unos 0,06 USD** |

Desde `prototype/`, con PostgreSQL activo y el puerto 8001 libre:

```powershell
..\.venv\Scripts\python.exe -X utf8 docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/ejecucion/lanzar.py .env docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos_r14/validacion_periodos_r14.py ejecutar --autorizado docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos_r14/salida
```

## Pendientes reales

| Pendiente | Situación |
|---|---|
| La corrección de D3 no se ha activado en una ejecución real | Probada offline con la salida real de P7 y una corrección construida. No se puede forzar: depende de que el intérprete omita la clave |
| Consultas con agrupación o JOIN y periodo | Van por SQL completo, sin periodo tipado: el filtro depende de la revisión del LLM. Límite de diseño |
| Léxico cerrado de periodos | Otra expresión («anteayer») no activa la guarda |
| Columna temporal elegida | `created_at` frente a `closed_at` depende del generador y de la revisión |
| Recuentos de 0 en P1 a P4 | No distinguen un día de diferencia; la frontera la comprueba `zona/comprobar_periodos.py` |
| Resto del plan | M2, instalación aislada, estado final, fusión y etiqueta, y batería del TFM |
