# E2: instalación reproducible de `assistant_config.conversation_turns`

Estado: corregido. Probado con pruebas simuladas y con PostgreSQL real en una
base desechable. **No se ejecutó sobre la base activa.**

## Contraste con el servicio

Fuente: `backend/app/services/conversation_context_service.py`.

| Uso | Sentencia del servicio | Requisito del DDL |
|---|---|---|
| Lectura | `SELECT created_at, payload … WHERE conversation_id = %s ORDER BY id DESC LIMIT 4` | `created_at` de tipo timestamp, porque se llama a `.isoformat()`. `payload` JSONB, porque se desempaqueta como `dict`. Índice `(conversation_id, id DESC)`. |
| Escritura | `INSERT (conversation_id, payload) VALUES (%s, Jsonb(payload))` | `id` y `created_at` necesitan valor por defecto, porque el INSERT no los informa. `payload` JSONB. |
| Orden | `ORDER BY id DESC` | `id` creciente: `BIGINT GENERATED ALWAYS AS IDENTITY`. |

**DDL instalado:**

- **Esquema:** `assistant_config`, con `IF NOT EXISTS`.
- **Columnas:**
  - `id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY`;
  - `conversation_id TEXT NOT NULL`;
  - `payload JSONB NOT NULL`;
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`.
- **Restricciones:**
  - `conversation_id <> ''`: el servicio no guarda turnos sin conversación;
  - `jsonb_typeof(payload) = 'object'`: el servicio guarda un objeto y la
    lectura lo desempaqueta.
- **Índice:** `idx_conversation_turns_conversation_id (conversation_id, id DESC)`.

## Mecanismo

`scripts/create_conversation_turns_table.py`. Sigue el patrón de
`create_monday_*`: `get_connection()`, `CREATE … IF NOT EXISTS`, `commit`, y
`rollback` ante cualquier error.

Todo ocurre en una sola transacción:

1. **Si la tabla no existe:** crea el esquema, la tabla y el índice
   (estado `created`).
2. **Si ya existe**, primero comprueba su compatibilidad con
   `information_schema`:
   - debe ser una tabla y no una vista;
   - debe tener las cuatro columnas, con tipos compatibles: `id` entero,
     `conversation_id` de texto, `payload` JSONB y `created_at` timestamp;
   - `id` y `created_at` deben tener valor por defecto o ser identity;
   - las columnas adicionales no pueden ser NOT NULL sin valor por defecto.
3. **Si es compatible** (estado `verified`): solo crea el índice si falta, y
   lo indica en `actions`.
4. **Si es incompatible** (estado `incompatible`): hace `rollback` sin
   ejecutar ningún DDL, enumera los problemas y termina con código 2.
   - **No borra, no altera columnas ni modifica datos.**
   - En particular, no añade las restricciones `CHECK` a una tabla existente.

## Cómo ejecutarlo y comprobarlo

Está documentado en el `README.md` del prototipo, sección 7.2. Desde
`prototype/`:

```powershell
python -m scripts.create_conversation_turns_table
```

- **Salida:**
  - `assistant_config.conversation_turns: created`, `verified` o
    `incompatible`;
  - las acciones realizadas;
  - con una tabla incompatible, los problemas encontrados y el código de
    salida 2.
- **Comprobación SQL:**
  - `SELECT to_regclass('assistant_config.conversation_turns');` no es `NULL`;
  - `SELECT indexdef FROM pg_indexes WHERE indexname = 'idx_conversation_turns_conversation_id';`
    devuelve el índice.
- **Segunda ejecución:** devuelve `verified` sin acciones.

## Pruebas

### Simuladas: `verificar_turnos_conversacion.py` (13, cadena offline)

Usan un cursor y una conexión falsos, sin base de datos.

- **Contraste DDL-servicio:**
  - las columnas del `SELECT`, `WHERE`, `ORDER BY` e `INSERT` se extraen del
    código real del servicio y coinciden con las del DDL;
  - las columnas que el INSERT omite tienen valor por defecto;
  - los tipos son los que exige el uso;
  - el índice coincide con la consulta;
  - todas las sentencias son idempotentes y el script no contiene `DROP`,
    `ALTER`, `UPDATE`, `DELETE` ni `TRUNCATE`.
- **Compatibilidad:**
  - se aceptan las variantes `integer` con secuencia, `timestamp` sin zona y
    columnas extra que admiten NULL;
  - se detectan una vista, una columna ausente, `payload` json o text,
    `created_at` sin valor por defecto, `id` sin identity y una columna extra
    obligatoria.
- **Transacción:**
  - creación (3 DDL y `commit`);
  - segunda ejecución sin DDL;
  - tabla sin índice: solo `CREATE INDEX`;
  - tabla incompatible: ningún DDL, `rollback` y `main()` con código 2.

### Real en una base desechable: `herramientas/probar_base_desechable.py`

Informe: `base_desechable_informe.json`.

- **Servidor:** contenedor aparte (`e2_turnos_desechable`), con la imagen
  local `pgvector/pgvector:pg17` (PostgreSQL 17.11).
  - Escucha en `127.0.0.1:55439`, sin volumen con nombre, con `--rm` y una
    contraseña aleatoria generada solo para esa ejecución.
  - No comparte nada con `tfm_postgres` ni con su volumen. Se eliminó al
    terminar.
- **Aislamiento del proceso:**
  - se ejecutó con `run_offline.py`, que no carga `.env` y solo permite
    loopback;
  - la herramienta rechaza el puerto de la base activa (5433) y no usa
    `get_connection()`;
  - no se usaron credenciales reales.

**Resultados:**

- **Base vacía:**
  - primera ejecución `created`; segunda `verified`, sin acciones y con la
    estructura idéntica;
  - columnas, valores por defecto, identity, restricciones e índice
    comprobados en el catálogo de PostgreSQL;
  - ida y vuelta real del servicio: 5 turnos guardados con
    `save_conversation_turn` y otro de una conversación distinta;
    `load_conversation_context` devuelve los 4 últimos en orden cronológico,
    con `recorded_at`, y excluye la otra conversación;
  - restricciones: rechaza `payload` que no es objeto, `conversation_id`
    vacío e `id` manual;
  - el plan de la lectura usa el índice `idx_conversation_turns_conversation_id`.
- **Tabla incompatible con datos** (`payload TEXT`, sin `created_at`):
  - resultado `incompatible`, con los dos problemas;
  - estructura y datos sin cambios.
- **Tabla compatible sin índice, con datos:**
  - resultado `verified`, con la acción "índice creado";
  - columnas, restricciones y filas sin cambios.

### Regresión

823 de 823, en la cadena y en todas las clases (`regresion.txt`).

## Archivos

- `scripts/create_conversation_turns_table.py`: nuevo.
- `verificar_turnos_conversacion.py`: nueva hoja de la cadena.
- `docs/revisiones/CONVERSATION_TURNS/herramientas/probar_base_desechable.py`:
  nuevo.
- `README.md`: paso de instalación en la sección 7.2.

Diff aislado: `CONVERSATION_TURNS.diff` (687 líneas, 4 archivos). El código
del backend no cambia.

## Comprobación de solo lectura en la base activa (2026-10-28)

Herramienta: `herramientas/inspeccion_lectura_base_activa.py`. Resultado:
`base_activa_lectura.json`.

- **Sesión y alcance:** sesión `READ ONLY`, consultas solo al catálogo, sin
  leer filas del historial, sin DDL y sin mostrar credenciales.
- **Compatible:** `id bigint identity`, `conversation_id text`,
  `payload jsonb` y `created_at timestamptz` con valor por defecto
  `CURRENT_TIMESTAMP`, todas NOT NULL. No hay problemas de compatibilidad.
- **Sin las restricciones `CHECK`** que añade una instalación nueva: solo
  tiene la clave primaria. El instalador no las añadiría.
- **Índice necesario presente con otro nombre:**
  `idx_conversation_turns_conversation (conversation_id, id DESC)`.
- **Qué haría hoy el instalador:** como busca el índice por nombre, crearía
  `idx_conversation_turns_conversation_id`, un **índice duplicado**.
  - **No se ejecutó.**
  - Antes de ejecutarlo en esta base, el instalador debe reconocer los índices
    equivalentes por su definición (pendiente, requiere autorización).
  - Con la tabla actual no hace falta ejecutarlo.

## Límites

- **No se ejecutó sobre la base activa.** Al hacerlo, el resultado esperado
  es `verified`, porque la tabla existe y el servicio la usa. Pero su
  estructura real no se ha inspeccionado:
  - si tiene otra forma compatible, el script la acepta y como mucho añade el
    índice;
  - si es incompatible, informa y no la cambia.
  - Ejecutarlo requiere tu autorización.
- **Tabla existente compatible:** no recibe las restricciones `CHECK`. Se
  informa la compatibilidad, no la equivalencia exacta.
- **Índice equivalente con otro nombre:** si la tabla ya tiene uno, se crea
  igualmente `idx_conversation_turns_conversation_id`, que quedaría
  duplicado. **Confirmado en la base activa:** el instalador no debe
  ejecutarse allí hasta corregir este punto.
- **Sin migración de datos ni retención:** no se purga el historial antiguo.
- **Rol de base de datos:** no se crea ningún rol ni se conceden permisos;
  el script usa la conexión configurada.
