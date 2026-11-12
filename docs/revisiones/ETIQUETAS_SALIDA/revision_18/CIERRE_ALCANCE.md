# Cierre del alcance acordado: versión final para las mediciones del TFM

Fecha: 2026-11-12. Documento sin cambios funcionales ni llamadas de pago. La evidencia de `45d3c88` y de los commits anteriores no se modifica. **Aprobado por el usuario (2026-11-12) con las limitaciones documentadas.** El commit que contiene esta versión del documento es el final del cierre: se fusiona por avance rápido en `main` y se etiqueta como `prototipo-r18-r20` (etiqueta anotada; `prototipo-r18-r7` se conserva). Su hash completo figura en la etiqueta y en `REANUDACION.md`.

## 1. Versión final

| | |
|---|---|
| Código | **`referencia_r20`** (`integracion/referencia_r20/indice.json`): 79 ficheros (`backend/app/**` y `backend/main.py`). Huella del backend `7e8e2bad4644c16fbea198b654008aa39452892a5c7b44faada1a2f149feef14` |
| Commit del código | **`afa2c80`**, el último cambio del backend. Desde entonces `backend/` no cambia (`git diff afa2c80 HEAD -- backend` vacío) |
| Commit etiquetado | El commit final del cierre (`prototipo-r18-r20`), descendiente de **`45d3c88`**: mismo código que `afa2c80`, con toda la evidencia y este cierre |
| Rama | `correccion/bateria`. `main` (`397350c`) es antecesor: la fusión es un avance rápido |
| Configuración de modelos | La validada (`LLM_PROFILE=validated`): extracción y comprobación de reglas, generación y reparación SQL y síntesis en `gpt-6.1-sol` con esfuerzo `medium`; el resto en `gpt-5.4-mini`. Las 8 variables van en el entorno del proceso, nunca en `.env` |
| Estado de datos | Caché de reglas documentales de 4 páginas (295216, 524322, 524330 y 98518), comprobada en cada congelación. Sin seeds, migraciones ni sincronizaciones durante este alcance |
| Regresión sin red | **1689 pruebas, 1652 correctas, 37 archivadas, 0 fallos** (hoja `verificar_propagacion_case_constantes.py`; igual con `run_all_verificar`) |

## 2. Mejoras terminadas en este alcance (rama `correccion/bateria`)

| Referencia | Mejora | Evidencia offline | Evidencia real |
|---|---|---|---|
| r16 | Correcciones de los fallos de la batería de mediciones (P7, P3b, P6, P8 y lecturas posicionales del evaluador) | 1609/0, mutantes 37/37 | Revalidación 1, incompleta por falta de saldo; superada por las siguientes |
| r17 | Revisor del estado tipado y citas por tramo del plan de salida (P1, P7) | Mutantes de la tanda 3 | Revalidación 2: 47/51 |
| r18 | Periodo acreditado para el revisor del estado (P1), D10 con keys mixtas (P8) | 1669/0, mutantes 17/17 | Revalidación 3: P1 y P8 3/3 |
| r19 | Corrección del planificador: solo retira autodependencias y conserva las dependencias válidas (P6) | Mutantes 16/16 | **No se activó** (0 autodependencias en 54 planes) |
| r20 | `null_propagation` frente a un CASE cerrado de constantes (E6) | 1689/0, mutantes 15/16 más 1 equivalente; SQL reales guardados | **No se activó** (0 de 6) |

**No quedan pendientes funcionales conocidos dentro del alcance acordado.** En las ejecuciones evaluadas, las 17 preguntas de la batería pasaron con r19 (50 de 51) y E6 pasó con r20 (6 de 6). Lo que queda abierto son limitaciones aceptadas (§5).

## 3. Evidencia real, separada por versión

**No se combinan versiones.** No hay ninguna ejecución de la batería completa con r20, así que no se declara 51/51.

| Ejecución | Código | Commit congelado y de resultados | Resultado | Coste |
|---|---|---|---|---|
| **Batería completa, tercera revalidación** | **r19** | `90197e7` / `cb48cea` | **50/51**: 44 éxitos directos y 6 tras aclaración (P3b y P6, 3 cada uno). Único fallo: E6 en R1, un falso rechazo documental | 3,59 USD, 57 peticiones, 376 intentos |
| **Revalidación acotada** | **r20** | `b73f7b6` / `45d3c88` | **E6 6/6 y E3b 1/1**, todos directos y sin reparaciones | 1,44 USD, 7 peticiones, 68 intentos |

Ejecuciones anteriores de la rama, solo como historia: batería 45/51 (`f905ed1`), revalidación 1 incompleta (`d951e72`) y revalidación 2 47/51 (`7e65b18`). Gasto real de la rama: unos 12,25 USD (3,30 + 0,86 + 3,06 + 3,59 + 1,44).

**Qué evidencia aplica a r20.** r20 solo cambia `sql_operation_facts_service.py`: un hecho consultivo de la revisión documental, sin efecto en los prompts ni en ninguna decisión determinista. En los 66 SQL grabados de todos los casos, ese hecho solo cambia en las 5 entradas con comparación frente a un CASE de constantes, todas de E6. Por eso las solicitudes de los otros 16 casos con r20 serían las mismas que con r19. Esto es un argumento por construcción, comprobado offline, **no una ejecución real de r20 sobre esos casos**.

## 4. Estado de las dos correcciones no activadas

- **r20 (comprobación de NULL frente a un CASE de constantes):**
  - **Probada offline:** 20 pruebas propias y conservación sobre 66 SQL grabados.
  - **Contrastada con SQL reales guardados:** los SQL original y reparado de E6 R1 de la tercera revalidación coinciden con la referencia v6 (matriz 30/30, complementos 7/7, E2 15/15); la comprobación nueva da `verified` sobre las peticiones reales grabadas.
  - **Sin activación en la ejecución real:** en las 6 E6 el modelo generó otras formas (3 booleanas con OR y 3 `CASE … > INTERVAL`).
  - Aunque se active, solo acredita que las filas sin rama aplicable quedan fuera. No acredita que las constantes de SLA ni las condiciones WHEN sean correctas; eso sigue en la revisión por regla.
- **Corrección del planificador (r19):**
  - **Probada offline:** pruebas y mutantes 16/16. Conserva las dependencias válidas y bloquea las referencias inexistentes o posteriores.
  - **Sin activación en real:** no hubo autodependencias en ninguna ejecución desde r19.
  - Como máximo, una llamada adicional por petición.

## 5. Limitaciones restantes

### Aceptables dentro del alcance

| Limitación | Observado | Por qué es aceptable |
|---|---|---|
| **Latencia de E6** | r19: 114,7, 205,9 y 207,0 s (las dos últimas con reparación). r20: de 102,7 a 124,3 s, mediana de unos 110 s, sin reparaciones. Histórico r7: 82–90 s | Es el coste de la revisión documental por regla con `gpt-6.1-sol` (extracción en caché, comprobación en cada petición). Una reparación añade unos 90 s y 0,18 USD. M2 (salida compacta del revisor) queda fuera de alcance |
| **Revisión errónea ocasional del revisor de operación (E3b)** | 1 de 3 en r19: marcó `requested_entity` como defecto con un motivo que dice que no lo hay. La única reparación lo resolvió (unos 13 s). 0 de 1 en r20 | Limitación de eficiencia: una reparación innecesaria. En la ejecución observada, la respuesta final fue correcta según el evaluador. La coherencia tipada no lee el texto del motivo |
| **Falso rechazo documental de E6** | Forma CASE frente a CASE: 3 de 9 ejecuciones antes de r20, 1 terminó en fallo; con r20 queda sin activar | r20 lo cubre para el CASE de constantes. Otras formas (CASE anidado, alias en CTE, comparación con columnas) siguen `unknown` y pueden pedir una reparación o fallar. En las ejecuciones evaluadas, esos casos terminaron en una reparación aceptada o en un fallo controlado, sin publicar datos incorrectos según el evaluador; es una observación, no una garantía |
| **Dependencia del LLM en las revisiones** | La aceptación documental depende del revisor | El backend valida contratos y referencias y, ante duda, bloquea; pero la decisión documental depende del revisor, que puede equivocarse en ambos sentidos. En las ejecuciones evaluadas (las baterías de este alcance y la revalidación de r20), los evaluadores no detectaron ninguna respuesta publicada con datos incorrectos. Es lo observado, no una garantía para toda ejecución |
| **Pocas ejecuciones por caso** | 3 rondas por caso; E6 9 + 6 | Señales, no tasas: la variabilidad es precisamente lo que medirá el TFM |
| Otras ya registradas en `CIERRE.md` | Vínculo valor-fila limitado, columnas sin zona documentada, «antes de hoy» como único límite relativo de la vía estructurada, catálogo (errores GraphQL con HTTP 200, `dict(ProjectCatalog)`), D14 sin navegador real | Documentadas y fuera del alcance acordado |

### Pendientes que impiden cerrar

**No quedan pendientes funcionales conocidos dentro del alcance acordado.** Solo quedaban las decisiones de versión del §6, aprobadas.

**Nota sobre las pruebas offline históricas:** el control de congelación de las pruebas offline de `bateria_mediciones/` y de `bateria_revalidacion_3/` falla ahora, porque su código congelado (f10781d y r19) ya no es el actual. Es el comportamiento esperado de una congelación histórica, igual que con las revalidaciones anteriores; esos ficheros se conservan intactos como evidencia.

## 6. Pasos para guardar la versión final y usarla en las mediciones

1. **Aprobación** de este cierre: hecha (2026-11-12).
2. **Fusionar** `correccion/bateria` en `main` por avance rápido (sin conflictos: `main` es antecesor).
3. **Etiquetar** el commit final como `prototipo-r18-r20` (anotada), con el mensaje «referencia_r20: batería r19 50/51; revalidación r20 E6 6/6 y E3b 1/1». `prototipo-r18-r7` se conserva.
4. **Push** de `main` y de la etiqueta, si quieres publicarlas (`origin/main` está en `aedfe54`).
5. **Al empezar cada sesión de mediciones:** arrancar con las 8 variables validadas en el proceso y comprobarlo con `integracion/prueba_frontend/verificar_arranque.py`, que ya exige `referencia_r20`. Las mediciones se congelan con el ejecutor de la batería, que comprueba código, modelos, reglas, referencias, puerto y zona antes de gastar.

No se proponen más mejoras.
