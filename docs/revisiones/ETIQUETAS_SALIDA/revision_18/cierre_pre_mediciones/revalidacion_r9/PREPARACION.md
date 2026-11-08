# Revalidación de `referencia_r9`: preparación (NO EJECUTADA, sin autorizar)

Fecha: 2026-11-08. Los resultados fallidos de r8 se conservan en `../revalidacion_r8/`.

## Decisión: tipo estructurado explícito

| | Tipo estructurado `before_current_day` | SQL completo solo si el límite no es representable |
|---|---|---|
| SQL final | Lo compila el backend: `columna < CURRENT_DATE` | Lo escribe el modelo |
| Autorización y filtros | Los de la vía estructurada, sin excepción | Dependen de los validadores de SQL libre y del revisor LLM |
| Riesgo de abuso | Una condición con forma cerrada | Hay que abrir una excepción a `structured_query`, que es justo lo que no debe poder pedir el modelo |
| Solicitudes actuales | Sin cambios si no aparece la expresión | Cambiaría la decisión de vía |

**Elegido: el tipo estructurado.** Es la solución mínima que conserva las garantías. SQL completo sigue sin poder usarse para un recuento simple.

**Alcance:** solo «antes de hoy». Es un léxico cerrado. Otras expresiones relativas («ayer», «esta semana») siguen sin representarse y se responden como no disponibles.

## Reglas del tipo

Se acredita solo desde texto del usuario: un criterio `origin=user`, distinto de `population`, cuya `statement`, su cita y la pregunta contienen «antes de hoy» una sola vez, sin negación ni otra expresión temporal.

La condición debe ser exactamente `kind=column` sobre una columna temporal autorizada de la entidad, `operator=lt`, `values=[]` y esa cita. Compila a `columna < CURRENT_DATE`, con la sesión en UTC: excluye la medianoche UTC de la transacción e incluye el microsegundo anterior.

**Una declaración del modelo no lo activa:** el tipo solo se ofrece si el backend lo acredita, el compilador lo valida de nuevo, y un SQL libre sigue rechazándose con `StructuredCountRequired`.

## Qué casos se repiten

| Caso | ¿Repetir? | Justificación |
|---|---|---|
| **T1, T2** | **Sí** | Son los que ejercitan el cambio y T1 falló |
| **E6 × 3** | **Sí** | No se ejecutó con r8; sigue pendiente por los cambios de esa versión |
| E3b | **No** | Pasó con r8. Usa SQL completo y no contiene la expresión |
| C5a, C5b | **No** | Pasaron con r8. Sin la expresión, la solicitud al modelo no cambia: una prueba reconstruye el esquema grabado de C5a y lo compara, y el prompt del sistema es idéntico |

**Riesgo aceptado:** E3b y C5 no se comprueban de nuevo con el LLM. El argumento es determinista para las solicitudes, y el compilador solo cambia en una rama inalcanzable sin ese `value_source`.

## Límites exactos

| Fase | Turnos | Máx. peticiones | Máx. intentos | Tope |
|---|---|---|---|---|
| F3 | T1, T2 | 2 | 30 | 2,50 USD |
| F4 | E6 × 3, cada una si la anterior pasa | 3 | 60 | 3,50 USD |
| **Global** | | **5** | **90** | **5,00 USD** |

El registrador cuenta los reintentos del SDK y reserva el peor caso de cada intento; el tope de F4 es `mín(3,50, 5,00 − gasto de F3)`. El primer caso que no pase detiene los demás. **Esperado:** 0,80-1,50 USD.

**Criterios:** los mismos de la preparación de r8 para T1, T2 y E6, sin cambios. T1 y T2 no demuestran por sus recuentos la frontera entre días: la comprueban `../zona/comprobar_dia_utc.py` y `../zona/comprobar_antes_de_hoy.py`, que el arnés ejecuta antes de gastar. Si fallan, no arranca.

**Congelación:** `congelado/indice.json` fija plan, backend `referencia_r9`, arnés y referencias, y el arnés se detiene si algo difiere.

## Comando (solo tras autorización expresa)

Desde `prototype/`, con PostgreSQL activo y el puerto 8001 libre:

```powershell
..\.venv\Scripts\python.exe -X utf8 docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/ejecucion/lanzar.py .env docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/revalidacion_r9/revalidacion_r9.py ejecutar --autorizado docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/revalidacion_r9/salida
```

Escrituras: hasta 5 filas en `conversation_turns` y los ficheros de `salida/`.
