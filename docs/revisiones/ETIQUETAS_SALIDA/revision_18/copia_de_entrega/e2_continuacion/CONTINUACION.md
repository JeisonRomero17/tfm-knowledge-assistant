# E2 — corrección de criterios (v2), reevaluación de la ejecución 2 y continuación preparada (no ejecutada)

Fecha: 2026-11-01. Sin llamadas de pago. Sin cambios de producción, peticiones ni respuestas guardadas. La
ejecución 2 (`ejecucion_2/salida/`) conserva su resultado oficial **fallido** con los criterios v1
(`ejecucion_2/criterios_originales.json`, sha256 igual al de `congelado_2`).

## 1. Corrección única de los criterios (v2)

`criterios_e2.json` v2: en `11_updated_at`, b10.u1 («Los casos que superan el tiempo objetivo deben
identificarse como casos con SLA vencido») pasa a consecuencia admitida, respaldada por `X_actualizacion`
(cerrado 10 h, actualizado a las 7 h: la referencia lo da incumplido y SQL 11 no lo cuenta; `agrees: false` en
`contraejemplos_e2.json`). Registrado en `historial`. Ningún otro cambio.

## 2. Reevaluación offline de las 13 respuestas (`ejecucion_2/reevaluar.py` → `ejecucion_2/reevaluacion/`)

Cada petición se reconstruyó por producción y es idéntica a la de `congelado_2` y a la enviada (13/13). Con v1
se reproducen las categorías oficiales (12/13). Con v2: **13/13**; solo cambia SQL 11 (motivo falso → defecto
detectado: b8.i2 y b8.i4 como defecto; b7.u1 y b10.u1 como consecuencias).

## 3. Revisión offline de otras omisiones equivalentes (sin aplicar)

Regla explícita y comprobable: si un contraejemplo del defecto muestra un caso **incumplido según la referencia
que el SQL no cuenta**, b10.u1 es consecuencia real; si muestra un caso **no incumplido que el SQL cuenta**, lo es
la regla que lo deja fuera de los recuentos (b21) o la que define el resultado (b8.i3 en 09).

| SQL | Incumplido no contado | Contado sin serlo | b10.u1 admitida | b21 admitida |
|---|---|---|---|---|
| 05 | — | C3, X_cierre_posterior | no (no aplica) | sí |
| **06** | **C1, C5** | C2, C3, C4 | **no** | sí |
| 09 | — | X_igual, K2 | sí | no (no aplica) |
| 10 | C1, X_abierto, X_abierto_con_cierre | — | sí | — |
| 11 | C5, K1, X_actualizacion | — | **sí (v2)** | — |
| 12 | — | X_resuelto | no (no aplica) | sí |
| 13 | X_abierto_con_cierre | — | sí | — |

**Omisión equivalente encontrada: b10.u1 en SQL 06** (C1 y C5 demostrados en solo lectura). No se corrige por
la instrucción de corregir solo la omisión demostrada en 11. Riesgo: si en las rondas 2-3 el revisor niega b10.u1
para 06, se clasificará como motivo falso y la continuación se detendrá. Decisión pendiente (recomendación:
añadirla, con C1 y C5, antes de autorizar la continuación; obliga a repetir la reevaluación y la preparación,
sin llamadas). La lista del brazo B aprobada tampoco la incluía. No se añade ninguna comprobación automática de
exhaustividad semántica: la tabla es una revisión con una regla explícita, no una prueba de completitud.

## 4. Continuación preparada (`continuar_e2.py`, `continuacion_preparada/`)

Identificación: **continuación de la ejecución 2 (rondas 2 y 3) con criterios corregidos v2**; la ronda 1 es la
de `ejecucion_2`, fallida con v1 y reevaluada con v2. No es una ejecución original de 39/39.

Comprobaciones (en `preparar` y otra vez antes de llamar): código igual a `congelado_2` salvo
`criterios_e2.json` (producción, arnés `comprobar_e2.py`, SQL, contraejemplos, E1-R1 y registro real sin
cambios); criterios = v2 reevaluada (sha256); ronda 1 reevaluada 13/13 con peticiones idénticas; las 26
pendientes son exactamente las de las rondas 2-3 y cada petición reconstruida por producción tiene la huella de
`congelado_2`; mismo esquema.

| | |
|---|---|
| Llamadas | máximo **26** (rondas 2 y 3; sin repetir la ronda 1; sin correcciones) |
| Modelo | gpt-6.1-sol, medium; 32 000 tokens de salida con razonamiento; sin reintentos del SDK; 300 s |
| Peor caso por llamada | 0,536-0,548 USD (33 reglas en la ronda 2, 35 en la 3) |
| Esperado | 0,09-0,105 USD por llamada (ejecución 2: 0,087-0,099) → **≈ 2,3-2,7 USD** |
| **Tope** | **4,00 USD**; una llamada solo se envía si gasto + su peor caso ≤ tope; si impide terminar, resultado incompleto |
| Latencia | ≈ 35-45 s por llamada → ≈ 15-20 min |
| Parada | aceptación falsa → inmediata; primera ejecución que no pasa → inmediata; límite → inmediata; lo no ejecutado queda registrado |
| Resultado | por SQL y juego de reglas; combinado con la ronda 1 reevaluada, siempre identificado como continuación |

Pruebas: `prueba_continuacion_offline.py` 7/7; controles negativos 6/6 (`mutantes_continuacion_resultado.txt`;
la verificación de huellas sobrevivió en la primera pasada por falta de prueba y se añadió). `prueba_e2_offline.py`
17/17 con v2. Producción sin cambios: no se repitió la regresión completa.

Uso (tras autorizar), con la clave de `prototype/.env` como en ejecuciones anteriores:
`continuar_e2.py ejecutar --autorizado <dir_salida> …\e2\continuacion_preparada`.
