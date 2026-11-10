# Instalación aislada desde cero de la base `9f92a69`

Fecha: 2026-11-09. Sin llamadas de pago, sin tocar el entorno activo y sin fusionar ni etiquetar.

## Base

**Commit `9f92a69`** (rama `alcance/temporal`, `referencia_r15`): conserva el cambio temporal validado y el revisor por regla original. El experimento M2 se cerró sin integrar en la rama `mejora/m2-b` (`integracion/latencia_e6/CIERRE_M2.md`, commit `a7bcabc`) y no forma parte de esta base.

## Cómo se aisló

| Elemento | Entorno activo, sin tocar | Entorno aislado |
|---|---|---|
| Código | Repositorio de trabajo | `git archive 9f92a69` en `C:\Users\User\tfm_aislada\prototype`: sin `.git`, `.env` ni cachés |
| Configuración | `.env` del usuario, no leído | `.env` nuevo desde `.env.example`, con contraseña generada y **sin claves de servicios externos** |
| PostgreSQL | `tfm_postgres`, volumen `prototype_tfm_postgres_data`, puerto 5433 | Proyecto `tfm_aislada`: contenedor `tfm_aislada_postgres`, volumen `tfm_aislada_tfm_postgres_data`, solo `127.0.0.1:5434` |
| Python | `llm_benchmark/.venv` | `.venv` nuevo, con Python 3.12.3 del sistema |
| Backend | Puerto 8000 (no estaba activo) | Puerto 8002, arrancado y detenido |

El cliente de OpenAI exige una clave para construirse al arrancar. Se usó un valor ficticio (`sk-aislada-sin-llamadas`) y no se hizo ninguna consulta.

## Qué se reprodujo desde cero

| Paso, según el README de la base | Resultado |
|---|---|
| `pip install -r requirements.txt` en un `.venv` nuevo | Correcto (75 paquetes; `pip_freeze.txt`) |
| `docker compose up -d`, con un override del nombre del contenedor | PostgreSQL 17 con pgvector |
| Los 7 scripts de esquema (§7.2) | Todos con salida 0; 22 tablas |
| `seed_operational_data` y `test_operational_data` (§7.3) | Correctos; relaciones sin huérfanos |
| **Datos idénticos a los de las validaciones** | Huellas md5 de `support.cases` y `public.invoices` iguales a las registradas. Referencias P5 = 40, P6 = 10, P8 = 32 y E6 = Luis Mendoza 4, Diego Salazar 3, José Castro 3 |
| Comprobaciones de zona: día UTC, «antes de hoy» y periodos | Las tres cumplen |
| Regresión offline con el `.venv` nuevo | **1559 pruebas, 37 omitidas, 0 fallos**; igual con `run_all_verificar` (276 clases) |
| `verificar_arranque.py --cargar-env .env` | Código `referencia_r15` y modelos validados |
| Backend en el puerto 8002 | Listo en 12,5 s: `[LLM CONFIG]` `validated`, warm-up de BGE-M3 correcto, `/api/health` y `/docs` responden 200, CORS admite `localhost:5173` |
| Frontend: `npm ci`, `npm run build` y `npm run lint` | Correctos; lint con 0 errores y 2 avisos, uno de ellos en `App OLD.tsx`, que es un fichero obsoleto |

Evidencia en `evidencia/`: logs de pip, scripts, npm y arranque; el override de Docker y el script de comparación de datos.

## Qué no se pudo reproducir aquí

| Pendiente | Motivo | Efecto |
|---|---|---|
| Índice de Confluence (`knowledge_chunks`, `confluence_page_structure`: 0 filas) | Requiere credenciales y el espacio de demostración | Sin RAG ni estructuras de página |
| Reglas documentales (`documentary_rules`: 0 filas) | Se extraen de Confluence con `gpt-6.1-sol`: es de pago | **E6 no puede ejecutarse** en este entorno |
| Semántica de Monday (`monday_board_semantics`: 0 filas) | Requiere el token y los tableros remotos | Sin consultas de Monday |
| Cualquier consulta por `POST /api/query` | Requiere OpenAI, de pago | Sin prueba de extremo a extremo en el entorno aislado |
| Descarga de BGE-M3 | Se usó la caché local de Hugging Face del usuario | No se probó una descarga limpia de unos 2 GB |

## Observaciones de reproducibilidad

1. **`docker-compose.yml` fija `container_name: tfm_postgres`.** Una segunda instancia choca con la activa, así que hizo falta un override. El README no lo advierte.
2. **El contenedor activo publica en `0.0.0.0:5433`,** mientras que el `docker-compose.yml` de la base pide `127.0.0.1`. El contenedor activo se creó con una configuración anterior. No se tocó.
3. **El README indica `npm install`;** aquí se usó `npm ci` para respetar `package-lock.json`.
4. **No se comprobó si el backend arranca con `OPENAI_API_KEY` vacía.** El `.env.example` la deja vacía.
5. **El evaluador de E6 de la base lee el recuento por posición.** La corrección por nombre de columna está solo en `mejora/m2-b` (`comparacion_m2/evaluador_e6.py`). Sin ella, una ejecución correcta puede darse por fallida, como ocurrió en M2.

## Estado del entorno aislado

Backend detenido y contenedor `tfm_aislada_postgres` parado. Se conservan el volumen `tfm_aislada_tfm_postgres_data` y la carpeta `C:\Users\User\tfm_aislada`, para repetir o desmontar cuando se decida.
