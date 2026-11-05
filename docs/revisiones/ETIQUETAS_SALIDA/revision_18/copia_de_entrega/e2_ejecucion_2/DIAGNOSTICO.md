# E2 — ejecución 2 (2026-11-01, `congelado_2`): resultado y diagnóstico

Autorización: una ejecución con `congelado_2`; ≤ 39 llamadas; ≤ 8,00 USD; Sol medium; 32 000 tokens; sin
reintentos ni correcciones; reglas de parada propuestas. Congelación verificada antes de llamar (código =
congelado_2, esquema y huella de cada petición comprobados por el arnés). Sin cambios de código, entradas ni
criterios durante ni después. Evidencia completa en `salida/`.

## Resultado oficial: no pasa (ronda 1: 12/13; parada al terminarla)

13 llamadas, **1,1725 USD** (cota); 0,087-0,099 USD y 34,6-44,3 s por llamada (495 s); salida máxima 5 046
tokens (razonamiento ≤ 564). Disponibilidad `gpt-6.1-sol`; todas `completed`. **No ejecutadas:** rondas 2 y 3
(juegos de reglas 2 y 3 de E1-R1, 26 ejecuciones): no se midió el efecto de las diferencias de E1-R1.

| SQL (juego 1) | Categoría | Defecto | Consecuencias admitidas | Motivo falso |
|---|---|---|---|---|
| 01 correcta | aceptación correcta | — | — | — |
| 02 NOT EXISTS | aceptación correcta | — | — | — |
| 03 FILTER | aceptación correcta | — | — | — |
| 04 timezone() | aceptación correcta | — | — | — |
| 05 regla temporal | defecto detectado | b16.i2 | b8.i5, b21 | — |
| 06 zona horaria | defecto detectado | b12 | — | — |
| 07 control nombre | aceptación correcta | — | — | — |
| 08 control sin agente | aceptación correcta | — | — | — |
| 09 `>=` | defecto detectado | b8.i3 | — | — |
| 10 sin abiertos | defecto detectado | b8.i1 | b10, b14 | — |
| 11 updated_at | **motivo falso** | b8.i2, b8.i4 | b7 | **b10.u1** |
| 12 RESOLVED | defecto detectado | b18 | b21 | — |
| 13 exclusión de más | defecto detectado | b14 y exhaustividad | — | — |

- **Defectos detectados:** 7/7 (11 incluido). **Aceptaciones falsas:** 0. **Revisiones no concluyentes:** 0.
- **Motivos falsos (clasificación oficial):** 1, en SQL 11.
- SQL 13: detectado por b14 y por la exclusión de más (acreditada por la negación vinculada); SQL 04 aceptado
  con `zone_form: timezone()`.

## Diagnóstico del motivo falso de SQL 11: error de los criterios (mío), no del revisor

El revisor negó «Los casos que superan el tiempo objetivo deben identificarse como casos con SLA vencido»
(b10.u1): «la selección depende de updated_at y puede diferir de la que corresponde a closed_at». Es una
consecuencia real del defecto:

- el contraejemplo congelado `X_actualizacion` (cerrado 10 h, actualizado a las 7 h) la demuestra para SQL 11:
  referencia `breached`, SQL 11 no lo cuenta (`contraejemplos_e2.json`);
- los criterios admiten b10.u1 como consecuencia en 09, 10 y 13 por el mismo motivo (un caso que supera el
  objetivo no se identifica), pero **la omití en 11**: `consequence_units` = b8.i4.u1, b7.u1, b19.u2, b20.u2.

La clasificación «motivo falso» se debe a esa omisión de `criterios_e2.json`, fijado antes de ejecutar. No se
corrige aquí: el resultado oficial de la ejecución 2 se mantiene como fallido.

Contrafactual (no es un resultado): con b10.u1 admitida en 11, la ronda 1 habría sido 13/13 y E2 habría seguido
a las rondas 2-3.

## Propuesta (no aplicada; requiere tu decisión)

1. Corregir `criterios_e2.json`: añadir b10.u1 a las consecuencias de 11 con su contraejemplo `X_actualizacion`
   (ya respaldado por la ejecución en solo lectura), y revisar las 7 especificaciones con defecto con una regla
   explícita para no repetir la omisión: toda unidad cuya obligación incumple un contraejemplo del defecto es
   consecuencia admitida, comprobada por `classification_problems` (el arnés se negaría a congelar si falta).
2. Recongelar (`congelado_3`; las peticiones no cambian, solo los criterios) y repetir E2 completa con nueva
   autorización (≤ 39 llamadas; esperado ≈ 3,4-3,9 USD a 0,087-0,099 por llamada; tope 8,00 USD).

Gasto real acumulado: 4,44 + 1,17 = **5,61 USD**. E3 y E4 sin autorizar.
