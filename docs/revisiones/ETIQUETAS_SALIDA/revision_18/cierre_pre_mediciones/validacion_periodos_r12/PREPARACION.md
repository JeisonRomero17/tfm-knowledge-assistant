# Validación real de los periodos sobre `referencia_r12`: preparación congelada (NO EJECUTADA, sin autorizar)

Fecha: 2026-11-08. El resultado fallido de r11 se conserva en `../validacion_periodos/`.

## Qué cambia respecto a r11

| Defecto | Corrección |
|---|---|
| **D1:** literales como `'yesterday'` aceptados en columnas temporales | El compilador solo admite fechas o instantes explícitos y válidos para el tipo: `date`, fecha; `timestamp`, fecha o instante sin zona; `timestamptz`, con zona opcional |
| **D2:** la corrección del estado podía perder el periodo | La corrección única nombra el periodo. Si queda fuera de la selección, el paso no se ejecuta |

**Una consulta sin el periodo no se publica como válida:** con «creadas ayer», si ningún criterio propio del usuario cita el periodo, el paso falla de forma controlada antes de generar SQL. También falla la compilación si una clave acreditada no usa el periodo tipado.

**Estado actual frente a hecho fechado:**

| Lectura | Ejemplo | Comportamiento |
|---|---|---|
| Estado | `están abiertos hoy`, `hay ... hoy` | No se exige ni se ofrece el periodo |
| Hecho | `se crearon ayer` | El periodo es obligatorio |
| Ambigua | `casos de hoy`, sin criterio del periodo | Se pide aclaración |

## Casos, criterios y límites

**Los mismos nueve casos, criterios y límites** que `../validacion_periodos/PREPARACION.md`: P1, P2, P3, P3b, P4, P5, P6, P7 y P8.

| | |
|---|---|
| Peticiones | **Máximo 11** |
| Intentos a OpenAI | **Máximo 110**, contando los reintentos del SDK |
| Tope efectivo | **2,50 USD** |
| Esperado | **0,55-0,75 USD** |

**P1 se repite** porque cambió el código que recorre. **E3b, C5 y E6 no se repiten:** sus solicitudes no cambian salvo en la corrección del estado de una pregunta con periodo, y no contienen periodos.

## Comando (solo tras autorización expresa)

Desde `prototype/`, con PostgreSQL activo y el puerto 8001 libre:

```powershell
..\.venv\Scripts\python.exe -X utf8 docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/ejecucion/lanzar.py .env docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos_r12/validacion_periodos_r12.py ejecutar --autorizado docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos_r12/salida
```
