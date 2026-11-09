# Plan consolidado de cierre del alcance

Fecha: 2026-11-08. Punto de control: `referencia_r10`, commit `48f9ca6`, sin fusionar ni etiquetar como versión final. `prototipo-r18-r7` se conserva. Cada paso con llamadas de pago necesita autorización expresa y una congelación previa.

## Orden

1. **Cambio A:** periodos temporales. Rama `alcance/temporal`, desde `48f9ca6`; `referencia_r11`.
2. **Validación real de A** (de pago, requiere autorización).
3. **Cambio B:** M2 variante B. Rama `mejora/m2-b`, desde el resultado de A; `referencia_r16` (r12 corrigió D1 y D2 del cambio A; r13, D3; r14 cerró el flujo temporal; r15, D10).
4. **Comparación de B** (de pago, requiere autorización).
5. **Instalación aislada:** último paso del cierre.
6. Estado final del alcance, fusión y etiqueta de la versión medida, por decisión del usuario.

## Cambio A: periodos temporales

**Definiciones aceptadas.** Referencia explícita UTC; `D` es el día UTC de la transacción. Intervalos semiabiertos.

| Expresión | Intervalo | `value_source` |
|---|---|---|
| hoy | `[D, D+1)` | `current_day` |
| ayer | `[D−1, D)` | `previous_day` |
| antes de hoy | `(−∞, D)` | `before_current_day` |
| esta semana | `[lunes de D, lunes siguiente)` | `current_week` |
| últimos siete días | `[D−6, D+1)`, siete días naturales incluido hoy | `last_seven_days` |

**Reglas:**
- Representación estructurada, sin excepciones hacia SQL libre en recuentos simples. Las agrupaciones temporales quedan fuera; lo que hoy funciona por SQL completo no se deshabilita.
- Se acredita solo desde texto del usuario. El compilador valida de nuevo y escribe el SQL.
- Los límites mostrados se leen en la misma transacción, con las mismas expresiones que usa la consulta, e indican la zona.
- En un seguimiento se conserva el periodo relativo y sus límites se recalculan para la nueva consulta.
- Los demás filtros y validaciones no cambian. Las columnas sin zona documentada conservan su aviso.

**Terminado cuando:** pasan las pruebas sin llamadas, los mutantes y la comprobación de solo lectura de las fronteras; cada caso real usa el periodo tipado y coincide con una referencia independiente; y las solicitudes sin expresión temporal no cambian. En ese caso E6, E3b y C5 no se repiten por A.

**Límite:** los datos son de septiembre de 2026, así que «hoy», «ayer», «esta semana» y «últimos siete días» dan 0 con datos reales. La frontera la acredita PostgreSQL con filas generadas.

## Cambio B: M2 variante B

Contrato con tabla de evidencias, `candidate_id` único y sin `summary`, con `expand_review` antes del `decide` actual. Las explicaciones por regla se conservan y `decide` y `resolve_sql_refs` no cambian. Diseño: `integracion/latencia_e6/propuesta_m2/PROPUESTA.md`.

### Diseño de la comparación

**El histórico no atribuye la mejora.** Los 79,4 s de E6 con r9 solo son contexto: el proveedor varía entre sesiones (89-149 tokens/s en lo registrado). La comparación usa una referencia contemporánea, con el contrato actual como control.

| Elemento | Definición |
|---|---|
| Brazos | **Control:** contrato actual, con el código de la versión anterior a B. **B:** contrato M2 |
| Entradas iguales | Mismos candidatos SQL, reglas, modelo y esfuerzo, congelados. Solo cambian el contrato de salida y sus frases del prompt |
| Intercalado | Bloques `C B` y `B C` alternados, sin separar los brazos en el tiempo |
| Revisor | H1 exacto, control R24 y control R22; 3 repeticiones por candidato y brazo: **18 llamadas** |
| Flujo completo | E6 por HTTP en 3 pares intercalados, 6 ejecuciones, con un servidor por brazo |

**Se miden por separado, sin combinarlas:** tokens de salida y de razonamiento; tiempo del revisor y tokens/s; tiempo completo de la petición. Se informan las diferencias por par, además de medias y medianas.

**Criterios fijados antes de ejecutar:**
- **Exactitud (obligatoria):** H1 aceptado 3/3 en cada brazo; R24 y R22 detectados 3/3 en cada brazo; ninguna aceptación falsa, que detiene la ejecución; E6 con exactitud completa en todas las ejecuciones; sin más reparaciones en B que en el control.
- **Tokens:** mediana de B al menos un 25 % inferior a la del control, emparejada.
- **Tiempo del revisor:** mediana de B al menos un 20 % inferior a la del control, emparejada, y en la misma dirección en al menos 7 de 9 pares.
- **Tiempo completo:** mediana de las diferencias por par a favor de B, en al menos 2 de 3 pares.

Si la exactitud falla o el ahorro no se confirma, B no se integra y queda documentado. Con 3 pares en E6 sigue siendo una señal.

**Presupuesto orientativo, a confirmar antes de ejecutar:** revisor, 18 llamadas, ≈ 1,6-2,0 USD, tope 3,00 USD; E6, 6 ejecuciones, ≈ 1,3-1,6 USD, tope 3,50 USD.

## Instalación aislada (último paso)

Validar la parte local: PostgreSQL en un proyecto y volumen Docker separados, esquemas, datos simulados, arranque del backend y `npm run build`, sin tocar el volumen actual ni `.env`. Confluence y Monday se documentan como dependencias externas. La consulta SQL y la extracción de reglas sobre esa base son opcionales.
