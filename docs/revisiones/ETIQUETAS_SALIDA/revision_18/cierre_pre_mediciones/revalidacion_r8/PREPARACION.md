# Revalidación de `referencia_r8`: preparación final (NO EJECUTADA, sin autorizar)

Fecha: 2026-11-08. Sustituye a los límites de `../PLAN_REVALIDACION.md` en lo que difieran. Arnés: `revalidacion_r8.py`. Pruebas: `prueba_revalidacion_r8_offline.py`.

## Límites finales

| Fase | Turnos | Máx. peticiones | Máx. intentos | Tope de fase |
|---|---|---|---|---|
| F1 | E3b | 1 | 15 | 2,00 USD |
| F2 | C5a → C5b, con aclaración condicional | **3** | 30 | 3,00 USD |
| F3 | T1 y T2 | 2 | 30 | 2,50 USD |
| F4 | E6 × 3, cada una si la anterior pasa | 3 | 60 | 3,50 USD |
| **Global** | | **9** | **135** | **5,00 USD** |

**Cómo se aplica:** cada fase es un servidor nuevo cuyo presupuesto es `mín(tope de la fase, 5,00 − gasto registrado)` y sus intentos, `mín(máximo de la fase, 135 − intentos usados)`.
- El registrador cuenta **cada intento HTTP a OpenAI**, reintentos del SDK incluidos, y reserva su peor caso antes de enviarlo.
- Un intento sin `usage`, como un 429, se imputa a su peor caso.
- Una fase no empieza con menos de 1,60 USD de margen global, porque un intento de Sol reserva hasta ≈ 1,54 USD.
- El turno condicional de C5b consume peticiones, intentos y presupuesto de F2 y del global.
- El primer caso que no pasa detiene todo lo que queda, sin repetir.

**Esperado:** ≈ 1,10-2,00 USD con la ruta de aclaración incluida.

## Ajustes respecto al plan

**C5b tiene dos rutas, registradas por separado:**

| Ruta | Turnos | Criterios propios |
|---|---|---|
| Directa | `C5b_directa` | Total 18, historial persistido |
| Aclaración | `C5b_aclaracion` | Identificador, pertinente (habla de facturas y de las rechazadas, con una opción sobre rechazadas), sin SQL, historial persistido |
| | `C5b_respuesta_fijada` | Total 18, `REJECTED` en el SQL y turno persistido |

La respuesta fijada, `Contar solo las facturas de Atlas que no estén rechazadas`, se envía con el `clarification_id` de la aclaración, sin elegir la opción por programa. Una aclaración no pertinente no recibe respuesta y suspende.

**E6 se contrasta bajo el contrato del ejecutor UTC:**

| Criterio | Qué comprueba |
|---|---|
| `contrato_utc_matriz_30_30`, `contrato_utc_complementos_7_7`, `contrato_utc_identidad` | Contraste independiente con la sesión en UTC |
| `contrato_utc_contraejemplos_e2` | Los 15 contraejemplos de E2 con sesión UTC |
| `ejecutor_utc_igual_referencia` | El SQL por el ejecutor real, frente a la referencia independiente congelada |
| `ejecutor_lima_igual_utc` | Conexiones iniciadas en UTC y en Lima dan las mismas filas por el ejecutor |

**El SQL aislado en Lima es diagnóstico:** se guarda en `diagnostico_lima.json` y en el resumen, junto a los criterios originales de dos zonas, y no decide el aprobado.

**T1 y T2 no demuestran la frontera entre días por sus recuentos.** Los datos son de septiembre de 2026 y el recuento sería el mismo con un día de diferencia. Cada turno lo declara en su resumen (`limite`). La frontera la comprueban
`../zona/comprobar_dia_utc.py`, que el arnés ejecuta antes de gastar y detiene todo si falla, y `DiaActualTests`.

## Congelación (`congelado/indice.json`)

Antes de arrancar, el arnés exige que coincidan con lo congelado:
- plan: peticiones, respuesta fijada, fases, límites y lista de criterios;
- huella del backend (`referencia_r8`);
- huellas del arnés, el registrador, el servidor y las herramientas de contraste;
- referencias: E3b, listado y total de Atlas, T1 = 40, T2 = 30, referencia independiente de E6 y md5 de `support.cases` y `public.invoices`.

Si algo difiere, se detiene sin arrancar el servidor. La congelación no se sobrescribe.

## Comando (solo tras autorización expresa)

Desde `prototype/`, con PostgreSQL activo y el puerto 8001 libre:

```powershell
..\.venv\Scripts\python.exe -X utf8 docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/ejecucion/lanzar.py .env docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/revalidacion_r8/revalidacion_r8.py ejecutar --autorizado docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/revalidacion_r8/salida
```

Escrituras: hasta 9 filas en `conversation_turns` y los ficheros de `salida/`.
