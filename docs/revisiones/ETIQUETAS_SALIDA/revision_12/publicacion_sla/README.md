# Publicación del texto operativo del SLA de Cobalto

Fecha: 2026-10-29, con autorización expresa del responsable de los datos.

- **Qué se publicó:** solo `../propuesta_documentacion_sla/texto_operativo.md`.
  No se publicó el README ni el historial de decisiones.
- **Sin otros cambios:** ni código, ni esquema, ni datos operacionales.
- **Sin LLM:** no se ejecutó la consulta real de E6 ni ninguna otra llamada al
  LLM.

## Pasos y resultados

| Paso | Acción | Resultado | Registro |
|---|---|---|---|
| 0 | Comprobación previa de solo lectura | Página 524330 en la versión 5, sin adjuntos. La sincronización no tenía páginas pendientes (36 sin cambios), así que sincronizar solo procesaría esta página, sin análisis de imágenes ni LLM. Se guardó una copia del contenido storage de la versión 5 | `previo/previo.json`, `previo/pagina_524330_v5_storage.html` |
| 1 | Ensayo local (sin envío) | El bloque añadido se normaliza exactamente al texto aprobado; el texto vigente no cambia; la sección es la última de la página; no hay marcadores de historial | `ensayo.json`, `fragmento_publicado.html` |
| 2 | Publicación | Antes del `PUT` se volvió a leer la página: versión 5 y contenido idéntico a la copia, así que no había cambios ajenos. `PUT /wiki/api/v2/pages/524330` con la versión 6 respondió HTTP 200. El mensaje de versión es «Precisión de las reglas de cálculo del cumplimiento del SLA» | `publicacion.json`, `pagina_524330_v6_storage.html` |
| 3 | Verificación del contenido publicado | Versión 6. El texto anterior se conserva como prefijo. El texto publicado, normalizado, es igual al aprobado. La página completa es igual a la esperada | `publicacion.json` |
| 4 | Sincronización incremental | Justo antes, `detect_changes` mostraba solo la página 524330 pendiente (5 → 6, sin adjuntos). `POST /api/confluence/sync` respondió HTTP 200: 1 actualizada (`chunk_count=3`, `attempts=1`), 35 sin cambios, 0 fallos y 0 eliminaciones | `previo_sync/previo.json`, `sincronizacion.json` |
| 5 | Índice (solo lectura) | Ver el detalle debajo de la tabla | `indice.json` (incluye los textos de los fragmentos) |

**Detalle del paso 5:**

- **Fragmentos y versión:** hay 3 fragmentos, todos de la versión 6 y con
  embedding. No queda ningún fragmento de la versión 5, y
  `confluence_sync_pages` está en la versión 6 (`synced`).
- **Reglas nuevas:** cada párrafo y cada elemento de lista del texto aprobado
  aparece **completo** en al menos un fragmento de la sección «Cálculo del
  cumplimiento del SLA».
- **Contexto:** los fragmentos llevan el título de la página, la ruta y el
  dominio `cobalto`.
- **Texto vigente:** sigue indexado (R1, R6 y la tabla de niveles).
- **Historial:** no se indexó ningún marcador de historial.

**Fragmentos indexados:**

| Fragmento | Sección | Contenido |
|---|---|---|
| `confluence_524330_0000` | — | Niveles de servicio y tabla de objetivos (sin cambios) |
| `confluence_524330_0001` | Cálculo del cumplimiento del SLA | Reglas vigentes (R1–R6, objetivo y SLA vencido); instante de referencia; zona horaria; fechas necesarias; fecha de cierre en abiertos; «Fechas inconsistentes» con la frase introductoria y los tres elementos. Termina a mitad de «Esta lista es exhaustiva… No sustituye a» |
| `confluence_524330_0002` | Cálculo del cumplimiento del SLA | Empieza a mitad del primer elemento («…transcurrido calculado es negativo: …») y sigue con el resto de la lista, «Esta lista es exhaustiva…», los estados sin regla, la medida, el tratamiento de las fechas y los casos indeterminados |

## Observación sobre el contexto (sin cambios)

**El problema:** el troceado separa la frase introductoria de la lista de su
continuación.

- `0002` contiene la lista y la declaración de exhaustividad, pero **no** la
  frase «Fechas inconsistentes. Son inconsistentes, y el cumplimiento del SLA
  del caso no puede determinarse, las fechas de un caso en estas situaciones:».
  Esa frase solo está en `0001`.
- Recuperado solo, `0002` muestra los supuestos sin el efecto («no puede
  determinarse») que los precede. Ese efecto sí aparece en `0002` en
  «Tratamiento de las fechas» y en «Casos indeterminados».

**Lo que lo mitiga:**

- los dos fragmentos se solapan;
- llevan la misma sección y el mismo título;
- la búsqueda documental añade fragmentos vecinos de la misma página
  (`neighbor_context`).

**Lo que no se ha comprobado:** que una consulta real recupere los dos juntos.
Reorganizar el troceado sería un cambio de código y no se ha hecho.

## Herramientas

Todas se ejecutan desde `prototype/`, sin LLM y sin imprimir credenciales.

- `herramientas/previo_lectura.py`: estado de la sincronización, versión,
  encabezados y adjuntos, y copia del contenido storage.
- `herramientas/publicar_texto_operativo.py`: ensayo local por defecto. Con
  `--publish` vuelve a leer la página, se detiene si cambió, publica y
  verifica.
- `herramientas/indice_lectura.py`: comprobación de solo lectura del índice.
