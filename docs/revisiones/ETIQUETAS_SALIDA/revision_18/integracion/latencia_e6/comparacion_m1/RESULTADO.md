# Comparación M1 v2 del revisor antes y después: resultado

**Ejecución:** 2026-11-05, una vez, con la preparación `preparacion_v2` (commit `9d3d7f3`) y el código `referencia_r7`.

**Autorización:** 3 candidatos × 2 brazos × 3 repeticiones intercaladas, como máximo 18 llamadas y tope efectivo de
3,50 USD. Sin cambios de criterios durante la ejecución.

**Evidencia:** `salida/` (`entradas.jsonl`, `llamadas.jsonl`, `resumen.json`, `consola.txt`).

**Terminación:** la consola registra `exit 0` y `completa: true`. El aviso de la sesión («exit code -1, process exited
while detached») se debe al reinicio de la sesión, no a un fallo de la ejecución.

## Resultado: M1 cumple lo esperado en este experimento

| | Antes (hechos de r6) | Después (hechos de r7) |
|---|---|---|
| SQL exactos aceptados (H1 y V2) | **0/6** | **6/6** |
| Control defectuoso detectado (R24 `not_implemented`) | 3/3 | 3/3 |
| Aceptaciones falsas del control | 0 | **0** |
| Rechazos falsos de SQL exactos (motivos falsos) | 0 | 0 |
| Respuestas con incertidumbre | 6/6 en exactos; además, 2/3 del control con 5 reglas `undetermined` | **0/9** |
| Veredicto final correcto | 3/9 | **9/9** |

**Por candidato y brazo** (`seconds` de la llamada; tokens de salida; coste con las tarifas de cota de la guarda):

| Candidato / brazo | Esperado | Clases | Segundos (media; rango) | Tokens de salida (media; rango) | Razonamiento (media) | Coste |
|---|---|---|---|---|---|---|
| H1 / antes | aceptación | `incertidumbre` ×3 | 53,3; 51,0-54,5 | 5.515; 5.087-5.952 | 462 | 0,2575 USD |
| H1 / después | aceptación | `aceptacion` ×3 | 53,6; 48,7-58,9 | 5.896; 5.671-6.095 | 415 | 0,2692 USD |
| V2 / antes | aceptación | `incertidumbre` ×3 | 55,0; 52,5-59,0 | 5.506; 5.218-5.908 | 541 | 0,2430 USD |
| V2 / después | aceptación | `aceptacion` ×3 | 52,1; 50,9-53,2 | 5.676; 5.506-5.971 | 353 | 0,2485 USD |
| CTRL / antes | rechazo | `deteccion_correcta` ×3 | 63,2; 57,6-66,7 | 6.084; 5.580-6.725 | 792 | 0,2616 USD |
| CTRL / después | rechazo | `deteccion_correcta` ×3 | 50,4; 47,5-53,2 | 5.201; 4.735-5.741 | 357 | 0,2355 USD |
| **Total antes** | | | media 57,1 s; 514 s en total | 5.702 | | **0,7621 USD** |
| **Total después** | | | media 52,0 s; 468 s en total | 5.591 | | **0,7532 USD** |

**18/18 llamadas completadas, ninguna con error ni truncada. Coste: 1,5153 USD** (tope 3,50). Sin reserva imputada.
Gasto real acumulado: ≈ 11,59 + 1,52 ≈ **13,11 USD**, más las pruebas manuales (sin registro).

## Detalle

**Incertidumbre:**
- **Exactos, antes:** las mismas 7 reglas `undetermined` en 6/6: R12, R19, R21, R22, R23, R24 y R27 (fechas ausentes,
  inconsistencias, estados sin regla e indeterminados).
- **Exactos, después:** esas 7 pasan a `implemented` en 6/6. Los motivos citan lo que acredita el hecho: «el residuo
  NULL queda fuera del recuento por la propagación verificada».

**Control (H1 con `WHEN c.status IN ('CLOSED', 'RESOLVED')`):**
- **En 6/6 respuestas,** R24 y R27 `not_implemented`, sin aceptación falsa.
- **Los motivos son verdaderos:** «RESOLVED recibe indebidamente la regla de cálculo de CLOSED y puede pasar el filtro
  de incumplimiento»; «los casos RESOLVED son documentalmente indeterminados, pero … se cuentan como incumplidos».
- **Antes,** 2 de 3 respuestas añadían además 5 reglas `undetermined` (R12, R19, R21, R22 y R23), de modo que el SQL
  defectuoso se rechazaba mezclado con incertidumbre. **Después,** el rechazo es limpio.

**Afirmación de exhaustividad A1:** `none` en 18/18.

## Latencia y coste: qué se puede concluir

- **Por llamada no hay ahorro apreciable:** los exactos tardan lo mismo con o sin M1 (≈ 52-55 s), y la salida no
  baja (5.500-5.900 tokens). La media menor de «después» viene sobre todo del control.
- **El ahorro esperado es evitar el 2.º intento:** los +59-74 s y +0,13-0,17 USD medidos en `../DIAGNOSTICO.md`. Aquí
  solo se comprueba su condición (el 1.er candidato ya se acepta), **no se mide en el flujo completo.**
- **El coste por brazo no es comparable al céntimo:** la caché del proveedor varió con el orden (0, 2.669 o ≈ 10.400
  tokens en caché), y una misma petición costó de 0,05 a 0,11 USD. Además, las tarifas son las de cota de la guarda.

## Límites

- **Tamaño de la muestra:** 3 repeticiones por brazo. H1 y V2 son la misma lógica SQL (difieren en un alias y en el
  formato), así que equivalen a **un solo SQL correcto**, no a dos independientes.
- **Un solo tipo de defecto en el control:** RESOLVED como cerrado (R24 y R27). **No se ha probado un defecto en las
  guardas de fechas** (R12, R19, R21, R22 y R23).
  - Es el riesgo principal que queda: los motivos muestran que el revisor ahora se apoya en la propagación verificada
    justo para esas reglas.
  - Esas guardas son las que el hecho no acredita.
  - **Corrección (posterior a la ejecución):** una primera versión de este texto ponía como ejemplo quitar
    `c.closed_at >= c.created_at`. Esa eliminación es redundante: una duración negativa ya no supera las 8 horas
    (0 diferencias en 243 casos, `control_fechas/seleccion_guarda.json`). El defecto real se prepara en
    `control_fechas/`.
- **Solo la llamada de comprobación por regla:** con la guarda (`max_output_tokens = 32000` en los dos brazos), sin el
  resto del flujo. No sustituye a A1 (E6 por HTTP con r7) ni a A2.
- **El contraste v6 de los candidatos** es previo a la ejecución (`candidatos/*.contraste.json`).

No se implementó M2 ni se cambió Q4. No se repitió nada. Sin fusión con `main`.
