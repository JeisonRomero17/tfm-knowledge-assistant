# Arranque para probar desde el frontend

> **2026-11-08:** en la rama `cierre/pre-mediciones` la referencia vigente es `referencia_r8`, sin revalidar con el LLM. Lo que sigue describe el procedimiento con r7; los comandos son los mismos.

> **2026-11-05:** el código es ahora `referencia_r7` = r6 + M1 (propagación de NULL de un CASE comparado con
> `INTERVAL '<literal>'`; `../latencia_e6/`). r7 aún no está validado en real; la comparación del revisor y A1/A2
> están preparados. La comprobación de arranque exige r7, huella `43fbdd40…`.

Actualizado: 2026-11-05. Rama `integracion/revision-18`.
- **`referencia_r6`** = `referencia_r5` más la corrección única de fragmentos SQL del planificador
  (`../fragmentos_planificador/`).
  - Con r5 se aprobaron por `POST /api/query` E6 (`../validacion_http/salida/`) y C5a/C5b (`salida_h2h3/`).
  - La validación HTTP del seguimiento con r6 está preparada, pero no ejecutada (`../validacion_http/PREPARACION_SEGUIMIENTO_R6.md`).
- **Siguiente paso:** una comprobación breve de la interfaz con esta versión, coordinada contigo.
- **Historial:**
  - ejecución 1 de la prueba manual: `referencia_r4` (commit `6aff630`), fallida, en `ejecucion_1_fallida/`;
  - ejecución 2: `referencia_r5` (commit `ef3c529`); seguimiento fallido, en `ejecucion_2/`.

## 1. Comprobación antes de arrancar (gratuita)

`verificar_arranque.py` usa la misma comprobación que el servidor de la validación HTTP (`../validacion_http/codigo.py`):

| Comprobación | Exige |
|---|---|
| `backend/app/**/*.py` y `backend/main.py` | Idénticos a `../referencia_r7/indice.json`: 78 ficheros, huella `43fbdd40…` |
| Variables de modelo del proceso | Las 8 de `referencia_r7` (tabla 2) |
| `llm_config.request_options` en cada etapa | `gpt-6.1-sol`, con esfuerzo `medium` |
| Opcional, `--salud URL` | `GET /api/health`: `{"status": "ok"}` |

- Si algo no coincide, termina con «NO ARRANCAR».
- Comprobado el 2026-11-05: sin las variables se niega; con ellas responde «OK: código de referencia_r7 y modelos
  validados».

## 2. Configuración

| Variable | Valor | Dónde |
|---|---|---|
| `DOCUMENTARY_EXTRACTION_MODEL` / `_EFFORT` | `gpt-6.1-sol` / `medium` | consola del backend |
| `DOCUMENTARY_CHECK_MODEL` / `_EFFORT` | `gpt-6.1-sol` / `medium` | consola del backend |
| `SQL_GENERATION_MODEL` / `_EFFORT` | `gpt-6.1-sol` / `medium` | consola del backend |
| `SYNTHESIS_MODEL` / `_EFFORT` | `gpt-6.1-sol` / `medium` | consola del backend |
| `PYTHONUTF8`, `PYTHONUNBUFFERED` | `1`, `1` | consola del backend (log legible y en vivo) |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8001` | consola del frontend |
| `OPENAI_API_KEY`, `POSTGRES_*`, Confluence, Monday | sin cambios: el backend los lee de `.env` | `.env` (no se muestra) |

- Sin las variables de modelo, las cuatro etapas caerían a `gpt-5.4-mini`.
- El planificador, el intérprete del estado, el plan de salida y los revisores usan `gpt-5.4-mini` en ambos casos.

## 3. Comandos (PowerShell)

**Antes:**
- comprueba que nada escucha en el 8001: `netstat -ano | Select-String ":8001 "`;
- si hay un servidor de una prueba anterior, ciérralo; tiene código anterior;
- el Vite del 5173 debe arrancarse con `VITE_API_BASE_URL`, porque el CORS solo admite el puerto 5173.

**Consola 1, backend en el 8001**, desde `prototype\`:

```powershell
$env:DOCUMENTARY_EXTRACTION_MODEL="gpt-6.1-sol"; $env:DOCUMENTARY_EXTRACTION_EFFORT="medium"
$env:DOCUMENTARY_CHECK_MODEL="gpt-6.1-sol"; $env:DOCUMENTARY_CHECK_EFFORT="medium"
$env:SQL_GENERATION_MODEL="gpt-6.1-sol"; $env:SQL_GENERATION_EFFORT="medium"
$env:SYNTHESIS_MODEL="gpt-6.1-sol"; $env:SYNTHESIS_EFFORT="medium"
$env:PYTHONUTF8="1"; $env:PYTHONUNBUFFERED="1"
..\.venv\Scripts\python.exe -X utf8 docs\revisiones\ETIQUETAS_SALIDA\revision_18\integracion\prueba_frontend\verificar_arranque.py
cmd /c "..\.venv\Scripts\python.exe -X utf8 -m uvicorn backend.main:app --host 127.0.0.1 --port 8001 > docs\revisiones\ETIQUETAS_SALIDA\revision_18\integracion\prueba_frontend\servidor_r6.log 2>&1"
```

- Arranca uvicorn solo si la comprobación termina en «OK: código de referencia_r7…».
- Sin `--reload`.
- **Log:** `cmd /c` escribe los bytes tal cual, en UTF-8 y sin decodificar.
  - En la ejecución 1, la tubería de PowerShell 5.1 (`| Tee-Object`) los decodificó con la página de códigos de la
    consola: acentos dañados y fichero en UTF-16.
  - Además, envuelve cada línea de stderr en un registro de error.
  - Comprobado el 2026-11-05 con una salida de prueba.
  - Para verlo en vivo, abre otra consola:
    `Get-Content -Wait -Encoding utf8 docs\revisiones\ETIQUETAS_SALIDA\revision_18\integracion\prueba_frontend\servidor_r6.log`.
  - Espera a `[STARTUP] Backend listo`.
- **Opcional,** con las mismas variables: `verificar_arranque.py --salud http://127.0.0.1:8001`.

**Consola 2, frontend**, desde `prototype\frontend\`:

```powershell
$env:VITE_API_BASE_URL="http://127.0.0.1:8001"
npm run dev -- --port 5173 --strictPort
```

Abre `http://localhost:5173`. Con `--strictPort`, Vite falla en vez de cambiar de puerto.

## 4. Comprobación breve de la interfaz

Las preguntas son las validadas por HTTP; cópialas literalmente.

| # | Dónde | Pregunta | Esperado (validado por HTTP) |
|---|---|---|---|
| 1 | Conversación nueva («+ Nueva conversación») | Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar». | Luis Mendoza 4, Diego Salazar 3, José Castro 3; sin asignar 0; SLA de 8 horas |
| 2 | Otra conversación nueva | Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado. | 5 facturas PROCESSED o PENDING, ninguna REJECTED, con «Criterios aplicados» |
| 3 | La misma conversación de la 2 | ¿Y cuántas son en total? | **18** |

**Qué mirar en la interfaz:**
- la respuesta se muestra completa, en markdown, con sus fuentes;
- la conversación conserva el contexto entre 2 y 3;
- «+ Nueva conversación» separa la 1 de la 2;
- un fallo controlado («Información pendiente») se ve como tal y no como un error genérico.

**Matices:**
- los casos abiertos se miden hasta «ahora», así que un recuento de E6 puede crecer con el tiempo sin ser un error;
- las reglas documentales salen de la caché (4 páginas guardadas).

## 5. Diferencias con la validación HTTP

- **Sin el registrador:** no hay tope de gasto. El SDK mantiene sus reintentos por defecto (2), igual que en la
  validación, que no los cambió.
- **Modelos, código y prompts:** los validados.
- **Coste estimado, a cargo de tu cuenta** (según la validación HTTP):
  - 1 ≈ 0,30-0,45 USD (≈ 0,43 con la reparación);
  - 2 ≈ 0,06 USD y 3 ≈ 0,06 USD;
  - **total ≈ 0,45-0,60 USD**.
- **Escrituras en la base activa** (flujo normal):
  - 3 filas en `conversation_turns`;
  - reglas solo si aparece una página que no está en caché.

## 6. Limitaciones conocidas: no se corrigen

- **Estabilidad:** cada caso se validó una vez; la variabilidad no está medida.
- **Revisión documental «no concluyente»:**
  - en V2 y en H1, la primera comprobación por regla terminó así sin acusar ningún defecto del SQL;
  - consumió la única reparación, y la segunda comprobación lo aceptó;
  - si la reparación también se rechaza, el paso SQL falla de forma controlada y no se publica el recuento.
- **Ámbito no ejecutado con salidas** (el fallo de la ejecución 1):
  - ahora la única corrección recibe un diagnóstico tipado;
  - todavía no se ha ejercitado en real: en H1 el intérprete acertó al primer intento;
  - si la corrección repite la estructura, el paso falla igual, de forma controlada.
- **Producción no fija `max_output_tokens`.**

## 7. Después

- Detén los dos servidores con Ctrl+C.
- Si me lo pides, analizo `servidor_r6.log` y las filas nuevas de `conversation_turns`, solo leyendo y sin llamadas.
