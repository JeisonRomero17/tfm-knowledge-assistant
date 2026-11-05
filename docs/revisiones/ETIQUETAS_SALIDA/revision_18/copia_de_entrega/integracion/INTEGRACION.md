# Integración de la revisión 18 — preparada (sin integrar, sin escrituras en la base activa, sin llamadas)

Fecha: 2026-11-05. Parte de `../CIERRE.md` y de la 3.ª secuencia C5a → C5b aprobada con `congelado_r3`.

## 0. Hecho en esta preparación

**1. Respaldo** (`prototype`):
- rama `respaldo/antes-revision-18`, commit `514b02a` sobre `dfb96de`, sin push;
- conserva los 1254 ficheros pendientes (40 modificados y 1214 nuevos: backend, `verificar_*`, scripts y
  `docs/revisiones`);
- revisión previa: `.env` y `.env.*` ignorados (`.gitignore`) y fuera del índice; ninguna credencial en los
  ficheros incluidos. El escaneo solo encontró las claves ficticias de prueba `sk-prueba-offline-sin-red` y
  `sk-ABCDEFGHIJKLMNOP1234`;
- el directorio de trabajo no cambió: se queda en esa rama y limpio. `main` sigue en `dfb96de`.

**2. Comprobaciones previas** (gratuitas):

| Comprobación | Resultado |
|---|---|
| Código de `prototype_r18` frente a `congelado_r3` | idéntico (85 ficheros) |
| Regresión sin red en `prototype_r18` | 1270 pruebas, 1233 aprobadas, 37 archivadas, 0 fallidas |
| Ficheros de `prototype` modificados después de crear `prototype_r18` (31-10, 16:28) | ninguno: la integración no pisa cambios posteriores |
| Diferencias `prototype` → `prototype_r18` | solo el conjunto de la revisión 18 (ver §1); ningún fichero solo en `prototype` |
| **Simulación de la integración** (exportación del commit de respaldo + 36 ficheros + subárbol `docs/…/revision_18`, en una carpeta temporal) | sha256 de los 36 ficheros iguales al manifiesto; **regresión 1270 / 1233 / 37 / 0** (`regresion_integracion_simulada.txt`) |
| **Backfill en simulación contra la base activa** (conexión forzada a solo lectura) | **36 páginas por guardar y 0 omitidas** (versión remota igual a la sincronizada); 3 páginas padre con 0 bloques (`backfill_simulacion_base_activa.txt`) |
| Estado actual de la base activa (lectura) | `assistant_config` existe; **`confluence_page_structure` y `documentary_rules` no existen**; `confluence_sync_pages` con 36 páginas, todas `synced`; `knowledge_chunks` 89; `conversation_turns` 374; `monday_pending_queries` 42 |

**3. Base de pruebas aislada** (`prueba_persistencia_aislada.py`):
- contenedor desechable `pgvector/pgvector:pg17`, sin volumen, en 127.0.0.1:5544;
- el script se niega a ejecutarse con otro destino;
- Confluence se sustituye por los HTML congelados y la extracción por la respuesta grabada de Sol.

**Resultado: 21/21** (`prueba_persistencia_aislada_resultado.json`). El contenedor quedó detenido y eliminado.

| Comprobación | Resultado |
|---|---|
| Sin las tablas nuevas, `sync_page` | falla (`UndefinedTable`), conserva los fragmentos previos y registra `error` |
| `create_documentary_rules_tables` | crea ambas tablas; es idempotente; ante una tabla incompatible devuelve 2 sin DDL |
| `backfill_page_structure` | sin `--aplicar` no escribe; `--aplicar` guarda 36 estructuras iguales a las congeladas (también `storage_sha256`); es idempotente |
| `sync_page` con tablas | `synced`; guarda la estructura en la misma transacción; una versión nueva retira la estructura y las reglas anteriores; un fallo posterior deshace también la estructura |
| Caché de reglas (almacén de producción) | 1.ª consulta: una extracción (31 reglas) y guardado; 2.ª: reutiliza sin llamar al modelo; versión distinta rechazada; borrar la página retira estructura y reglas |

**4. Validación del backend integrado preparada** (`validar_integrado.py`): pruebas sin red
`prueba_validar_integrado_offline.py`, 8/8. Detalles en §4.

## 1. Diff de integración

- **`INTEGRACION.diff`** (5996 líneas) y **`manifiesto_sha256.txt`**: 36 ficheros.
  - **8 nuevos:** `llm_config`, el repositorio de reglas, la estructura de páginas, los servicios de extracción y
    de comprobación por regla, los dos scripts y `verificar_reglas_automaticas.py`;
  - **28 modificados:** 11 servicios, `soporte_citas_sql.py` y 16 `verificar_*`.
- **Además, el subárbol `docs/revisiones/ETIQUETAS_SALIDA/revision_18/`** de `prototype_r18`, sin `__pycache__`:
  la nueva hoja de pruebas lee de él sus fijaciones (registros de E1-E4, evaluador y congelaciones). Hoy son 965
  ficheros (`manifiesto_docs_revision_18.txt`) más esta carpeta `integracion/`. Escaneo de credenciales: solo
  `sk-prueba-offline-sin-red`.
- **No se copia `docs/revisiones/REANUDACION.md`:** la versión de `prototype` es la vigente.
- **El frontend no cambia.**

## 2. Operaciones exactas sobre la base activa (no aplicadas)

**A. `python -m scripts.create_documentary_rules_tables`.** Una transacción:

```sql
CREATE SCHEMA IF NOT EXISTS assistant_config;              -- ya existe: sin efecto
CREATE TABLE IF NOT EXISTS assistant_config.confluence_page_structure (
    page_id TEXT NOT NULL, version INTEGER NOT NULL, storage_sha256 TEXT NOT NULL, structure JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (page_id, version, storage_sha256),
    CONSTRAINT confluence_page_structure_object_check CHECK (jsonb_typeof(structure) = 'object'));
CREATE TABLE IF NOT EXISTS assistant_config.documentary_rules (
    page_id TEXT NOT NULL, version INTEGER NOT NULL, storage_sha256 TEXT NOT NULL, contract_sha256 TEXT NOT NULL,
    model TEXT NOT NULL, rules JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (page_id, version, storage_sha256, contract_sha256, model),
    CONSTRAINT documentary_rules_object_check CHECK (jsonb_typeof(rules) = 'object'));
```

Es aditiva: no altera ni borra nada existente. Si existiera una tabla incompatible, termina con 2 sin DDL.

**B. `python -m scripts.backfill_page_structure --aplicar`** (antes, el mismo comando sin `--aplicar`).
- Lee `confluence_sync_pages` (36 `synced`) y descarga el HTML de cada página de Confluence (lectura).
- Por cada una de las 36 páginas, en **una sola transacción** con commit al final:

```sql
DELETE FROM assistant_config.confluence_page_structure WHERE page_id = $1 AND NOT (version = $2 AND storage_sha256 = $3);  -- tabla vacía: 0 filas
DELETE FROM assistant_config.documentary_rules         WHERE page_id = $1 AND NOT (version = $2 AND storage_sha256 = $3);  -- tabla vacía: 0 filas
INSERT INTO assistant_config.confluence_page_structure (page_id, version, storage_sha256, structure)
VALUES ($1, $2, $3, $4) ON CONFLICT (page_id, version, storage_sha256) DO UPDATE SET structure = EXCLUDED.structure;
```

Resultado esperado: 36 filas en `confluence_page_structure`. No toca `knowledge_chunks`, embeddings ni
`confluence_sync_pages`.

**C. Durante las validaciones de §4** (flujo normal de producción, no son migraciones):
- `documentary_rules`: una fila por página de la evidencia de E6 cuyas reglas se extraigan (3 en E3a: 295216,
  524330 y 98518), con `model = gpt-6.1-sol`;
- `conversation_turns`: una fila por turno (9 filas en 8 conversaciones);
- `monday_pending_queries`: solo si una consulta de Monday requiriera confirmación. No se espera.

**No se ejecutan:** sincronización de Confluence, `embed_confluence`, seeds, migraciones de Monday ni
`docker compose down -v`.

## 3. Procedimiento de integración (requiere autorización)

Desde `prototype/`:
1. `git switch -c integracion/revision-18`. Parte del respaldo; el directorio de trabajo no cambia.
2. Copiar los 36 ficheros del manifiesto y el subárbol `docs/…/revision_18` desde `prototype_r18`, y comprobar los
   sha256 contra `manifiesto_sha256.txt`.
3. Regresión sin red en `prototype`. Debe dar 1270 / 1233 / 37 / 0.
4. Base activa: §2.A y luego §2.B (primero sin `--aplicar` y después con `--aplicar`).
5. Arranque HTTP sin LLM: uvicorn del código integrado en **8001** y `GET /api/health`. Carga BGE-M3; el 8000 no se
   toca.
6. Validaciones de §4.
7. Si pasan: commit en `integracion/revision-18`. La fusión con `main` es decisión tuya.
8. Variables de modelos en `.env`, para tu prueba desde el frontend. Las añades tú:
   `DOCUMENTARY_EXTRACTION_MODEL`, `DOCUMENTARY_CHECK_MODEL`, `SQL_GENERATION_MODEL` y `SYNTHESIS_MODEL` =
   `gpt-6.1-sol`, y sus `*_EFFORT` = `medium`. El arnés de §4 las fija por sí mismo y no depende de `.env`.

**Reversión:**
- **Código:** `git switch respaldo/antes-revision-18`, o `git checkout respaldo/antes-revision-18 -- .` sobre la
  rama de integración, y reiniciar el backend.
- **Tablas nuevas:** son aditivas y el código anterior no las lee, así que pueden quedarse. Borrarlas
  (`DROP TABLE assistant_config.documentary_rules, assistant_config.confluence_page_structure`) es destructivo y
  solo se hará con autorización expresa.
- **Filas de las validaciones en `conversation_turns`:** identificables por los `conversation_id` de `resumen.json`;
  se conservan salvo indicación tuya.
- **Variables de `.env`:** el código anterior las ignora.

## 4. Validaciones del backend integrado (preparadas; requieren autorización)

**Arnés `validar_integrado.py`.**
- Se ejecuta en proceso, sobre el código integrado y la **base activa real**. No hay almacén en memoria: las
  estructuras, la caché de reglas y el historial de conversación son los de producción.
- **Límite de gasto efectivo:** la guarda de E3 envuelve todas las `responses.parse` del proceso.
  - Antes de cada llamada compara lo gastado más el peor caso de esa llamada con lo que queda del **tope total de
    3,00 USD**.
  - Máximo de llamadas por turno: 40 en E6 y 15 en el resto; **150 en total**.
  - Un límite detiene el turno y todos los siguientes.
  - Sin reintentos del SDK.
- **Modelos:** la configuración aprobada en `congelado_r3`, que el arnés fija.
- **Paradas previas** (gratuitas), antes de cualquier llamada:
  - backend distinto del de `congelado_r3`;
  - tablas o estructuras ausentes, o menos de 36;
  - reglas ya guardadas (V1 no ejercitaría la extracción);
  - Confluence en otra versión;
  - referencias SQL, Monday o E3b distintas de las congeladas;
  - salida con contenido.

| Turno | Qué comprueba | Llamadas máx. | Esperado (USD) |
|---|---|---|---|
| V1 E6, 1.ª | Criterios de E3a: datos actuales, matriz 30/30 en UTC y Lima, contraejemplos de E2, complementos e identidad, cada fila en la respuesta. **Además, reglas extraídas y guardadas en `documentary_rules`** | 40 | 0,45-0,60 |
| V2 E6, 2.ª (otra conversación) | Los mismos criterios. **Además, reglas desde la caché: ninguna `RuleExtraction` ni reglas nuevas** | 40 | 0,35-0,50 |
| E3b | Los 6 criterios de E3b | 15 | ≈ 0,06 |
| C1, C2, C3, C4 | Criterios de E4 | 15 cada uno | ≈ 0,14 en total |
| C5a | Criterios de E4: 5 filas, ninguna REJECTED, cada fila en la respuesta | 15 | ≈ 0,06 |
| **C5b (misma conversación, solo si C5a pasa)** | Criterios de E4 (18, sin LIMIT). **Además, el turno anterior está persistido en `conversation_turns`** | 15 | ≈ 0,06 |
| **Total** | | **≤ 150** | **≈ 1,1-1,4 USD; tope efectivo 3,00 USD** |

Corrección del presupuesto de `../CIERRE.md`: aquella lista omitía C5a → C5b con historial persistido. Ahora está
incluido. Gasto real acumulado hasta hoy: **9,67 USD**. Con el tope, como máximo 12,67.

**Diagnóstico registrado, no criterio:**
- correcciones de síntesis;
- `[SQL REPAIR FIELD REMOVAL ALLOWED]` y `[ANALYSIS STATE REVIEW INCONCLUSIVE]`: no se fuerzan; si no se activan,
  siguen como limitación;
- la vía SQL;
- las llamadas por formato.

**Después:** una prueba breve desde el frontend, a cargo tuyo.
- Backend integrado en 8001 con `.env` (§3.8) y frontend con `VITE_API_BASE_URL=http://127.0.0.1:8001`.
- Dos preguntas bastan:
  - **E6:** con las reglas ya en caché, debe coincidir con V1 y V2;
  - **«Muéstrame 5 facturas…» → «¿Y cuántas son en total?»** en el mismo chat: 5 facturas y luego 18.
