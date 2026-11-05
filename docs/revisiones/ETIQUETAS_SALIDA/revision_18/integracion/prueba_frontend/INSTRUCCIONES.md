# Prueba breve desde el frontend (preparada; la ejecutas tú)

Fecha: 2026-11-05. Rama `integracion/revision-18`. V1 y V2 de `../v1v2_b/` quedan **aprobados** y no se repiten.
La preparación no hizo llamadas de pago. Las llamadas de esta prueba las haces tú desde el navegador.

## 1. Arranque comprobado (gratuito)

`verificar_arranque.py` y un arranque real de uvicorn en el puerto 8001 (`arranque_verificacion_8001.log`):

| Comprobación | Resultado |
|---|---|
| `backend/app` idéntico a `referencia_r4` (77 ficheros, mismo criterio de huella que el arnés) | sí |
| `backend/main.py` (fuera de `referencia_r4`) sin cambios desde `834b49a` | sí |
| Las 8 variables de modelo del proceso iguales a `models_env` de la validación | sí |
| `llm_config.request_options` resuelve cada etapa como en la validación | sí |
| Arranque: BGE-M3 cargado y calentado (1024 dimensiones); backend listo | sí, en 8 s |
| `GET /api/health` | `{"status": "ok"}` |
| Preflight CORS desde `http://localhost:5173` a `POST /api/query` | 200, origen permitido |
| Sin las variables, la comprobación se niega a arrancar | sí |

El servidor de la comprobación se detuvo. No se tocaron tu uvicorn del puerto 8000 ni tu Vite del 5173.

## 2. Configuración

| Variable | Valor | Dónde |
|---|---|---|
| `DOCUMENTARY_EXTRACTION_MODEL` / `_EFFORT` | `gpt-6.1-sol` / `medium` | consola del backend |
| `DOCUMENTARY_CHECK_MODEL` / `_EFFORT` | `gpt-6.1-sol` / `medium` | consola del backend |
| `SQL_GENERATION_MODEL` / `_EFFORT` | `gpt-6.1-sol` / `medium` | consola del backend |
| `SYNTHESIS_MODEL` / `_EFFORT` | `gpt-6.1-sol` / `medium` | consola del backend |
| `PYTHONUTF8`, `PYTHONUNBUFFERED` | `1`, `1` | consola del backend (log legible y en vivo) |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8001` | consola del frontend |
| `OPENAI_API_KEY`, `POSTGRES_*`, Confluence, Monday | **sin cambios**: los lee el backend de `.env` | `.env` (no se muestra) |

- Las variables de modelo deben estar en la consola del backend.
- El backend llama a `load_dotenv()` sin `override`, así que estas variables tienen precedencia sobre `.env`.
- Sin ellas, las cuatro etapas caerían a `gpt-5.4-mini` (el planificador y los revisores usan mini en ambos casos):
  **no** sería la configuración validada.

## 3. Comandos exactos (PowerShell)

**Antes:** detén tu Vite actual del puerto 5173 (Ctrl+C en su consola). Tiene que reiniciarse con
`VITE_API_BASE_URL`, y el CORS solo admite el puerto 5173. Tu uvicorn del 8000 puede seguir como está.

**Consola 1, backend en el 8001**, desde `prototype\`:

```powershell
$env:DOCUMENTARY_EXTRACTION_MODEL="gpt-6.1-sol"; $env:DOCUMENTARY_EXTRACTION_EFFORT="medium"
$env:DOCUMENTARY_CHECK_MODEL="gpt-6.1-sol"; $env:DOCUMENTARY_CHECK_EFFORT="medium"
$env:SQL_GENERATION_MODEL="gpt-6.1-sol"; $env:SQL_GENERATION_EFFORT="medium"
$env:SYNTHESIS_MODEL="gpt-6.1-sol"; $env:SYNTHESIS_EFFORT="medium"
$env:PYTHONUTF8="1"; $env:PYTHONUNBUFFERED="1"
..\.venv\Scripts\python.exe -X utf8 docs\revisiones\ETIQUETAS_SALIDA\revision_18\integracion\prueba_frontend\verificar_arranque.py
cmd /c "..\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8001 2>&1" | Tee-Object -FilePath docs\revisiones\ETIQUETAS_SALIDA\revision_18\integracion\prueba_frontend\servidor_8001.log
```

- Arranca uvicorn solo si la comprobación termina en `OK: código de referencia_r4 y modelos de la validación`.
- Sin `--reload`, para que el código no cambie durante la prueba.
- Espera a `[STARTUP] Backend listo`.
- Opcional, en otra consola con las mismas variables: `verificar_arranque.py --salud http://127.0.0.1:8001`.

**Consola 2, frontend**, desde `prototype\frontend\`:

```powershell
$env:VITE_API_BASE_URL="http://127.0.0.1:8001"
npm run dev -- --port 5173 --strictPort
```

Abre `http://localhost:5173`. Con `--strictPort`, Vite falla en vez de cambiar de puerto si el 5173 sigue ocupado.

## 4. La prueba

Copia las preguntas literalmente: son las validadas.

**1. E6 en una conversación nueva** (botón «+ Nueva conversación»):

> Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar».

**2. Seguimiento**, en **otra** conversación nueva:

> Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.

Y, **en esa misma conversación**:

> ¿Y cuántas son en total?

## 5. Qué esperar (referencias de la validación)

| Turno | Referencia | Nota |
|---|---|---|
| E6 | Luis Mendoza 4, Diego Salazar 3, José Castro 3; sin asignar 0; SLA de 8 horas | Los casos abiertos se miden hasta «ahora», así que un recuento puede crecer con el tiempo sin ser un error. Para verificarlo, la referencia v6 de solo lectura (`revision_12/referencia_v6/`) se puede ejecutar después |
| Listado | 5 facturas, ninguna REJECTED (PROCESSED o PENDING), con número y estado | Cualquier 5 de las 18 de la referencia congelada |
| Total | **18**, sin quedarse en las 5 mostradas | Carga el turno anterior del historial persistido |

**Reglas documentales:**
- se esperan desde la caché: hay 4 páginas guardadas (295216, 524322, 524330, 98518);
- si la recuperación trae otra página, el flujo normal la extraerá y guardará una fila nueva; no es un fallo.

## 6. Diferencias con la validación (léelas antes)

- **Sin la guarda del arnés:**
  - no hay tope de gasto, ni de llamadas, ni de 32.000 tokens de salida para Sol;
  - el SDK conserva sus reintentos por defecto (`max_retries=2`), así que un 429 o un 5xx podría repetir una llamada.
  - Modelos, esfuerzos, código y prompts son los validados.
- **Coste estimado, a cargo de tu cuenta:**
  - E6 ≈ 0,30-0,45 USD (≈ 0,13 más si usa la reparación, como V2);
  - listado ≈ 0,07 USD y total ≈ 0,06 USD;
  - **en total ≈ 0,45-0,65 USD**.
- **Escrituras en la base activa** (flujo normal): 3 filas en `conversation_turns`, y reglas solo si aparece una
  página nueva.

## 7. Limitación conocida: no se corrige

- **Qué pasó en V2:** la primera comprobación por regla terminó como «Revisión no concluyente»: `review_errors: 7`,
  `sql_errors: 0`.
  - El revisor marcó `undetermined` las unidades sobre la exclusión de fechas ausentes o inconsistentes.
  - No acusó ningún defecto del SQL.
- **Consecuencia:** se consumió la única reparación (4 llamadas más, ≈ 0,13 USD), y el candidato reescrito se aceptó.
- **Si en la prueba la reparación también se rechaza,** el paso SQL falla de forma controlada y no se publica un
  recuento.
- **Por decisión expresa, no se añaden cambios** para esta variabilidad del revisor documental. Ver
  `../v1v2_b/RESULTADO.md`.

## 8. Después

- Detén los dos servidores con Ctrl+C. Para volver a tu Vite habitual, arráncalo en una consola sin
  `VITE_API_BASE_URL`.
- `servidor_8001.log` contiene el log del backend: planificación, SQL, comprobaciones y `[PERF]`. No muestra la
  clave.
- Si me lo pides, lo analizo junto con las filas nuevas de `conversation_turns`, solo leyendo y sin llamadas.
