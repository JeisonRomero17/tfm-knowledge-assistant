# M1: propagación de NULL de un CASE comparado con INTERVAL '<literal>' (2026-11-05)

**Origen:** `DIAGNOSTICO.md`. En 4/4 ejecuciones grabadas de E6, el 1.er candidato
`(CASE … ELSE NULL END) > INTERVAL '8 hours'` recibió `null_propagation: unknown` («uso distinto de una comparación
con un número…»), y la comprobación por regla fue no concluyente (+59-74 s y +0,13-0,17 USD por la reparación).

**Código:** `backend/app/services/sql_operation_facts_service.py`. Diff en `M1_CAMBIOS.diff`, con la base igual a
`referencia_r6` por sha256. Nueva referencia: `../referencia_r7/indice.json` (huella `43fbdd40…`).

## Comportamiento real comprobado (solo lectura): `semantica_pg.json`

| Comprobación | Resultado |
|---|---|
| `pg_operator`/`pg_proc` de `interval` con `=`, `<>`, `<`, `>`, `<=`, `>=` | las 6 funciones son `proisstrict = true` |
| `NULL::interval <op> INTERVAL '8 hours'` (y con el literal a la izquierda) | NULL en los 7 casos |
| CASE de intervalo con residuo NULL, comparado con `> INTERVAL '8 hours'` en un WHERE | excluye las filas sin fecha y las inconsistentes (cuenta 1 de 3) |
| Contraejemplos: `IS DISTINCT FROM`, `COALESCE(…)`, `NOT (…)` | dan `true`, `true` y sigue NULL: no son la forma acreditada |

## Cambio (acotado)

- **`_comparison_span`:** acepta como constante, además de un número (comportamiento previo), solo
  `INTERVAL '<literal simple>'`:
  - un token `INTERVAL` seguido de un literal entre comillas simples, sin prefijos `E`/`U&` ni `$$`;
  - a cualquier lado;
  - con los operadores de `_NULL_REJECTING`.
- **Sigue exigido:**
  - residuo NULL;
  - ramas estrictas frente a NULL (`_null_strict_columns`, sin cambios);
  - cada uso en una conjunción de un WHERE positivo (`_positive_filter`, sin cambios).
- **`null_propagation` verificada** añade `compared_with` (`number` | `interval_literal`) y
  `residual_excluded: true`.
- **Motivo de `unknown`:** ahora menciona «un número o un INTERVAL literal».
- **La docstring del servicio** dice expresamente que el hecho no acredita que las condiciones WHEN implementen reglas
  documentadas.

**Lo que no cambia:**
- `context` (sigue `other` para un CASE de valor), las ramas y el filtro positivo;
- la comprobación por regla y su contrato (el prompt ya dice que `null_propagation` verificada excluye el NULL y que
  «eso no acredita los datos inconsistentes»);
- ningún código determinista usa `null_propagation` para aceptar (la prueba Q4 se retiró en la revisión 17).
- **Observación sin cambio:** el prompt de la revisión de operación (`sql_semantic_validator_service.py`, línea ≈1097)
  aún menciona «missing_not_excluded con null_propagation verificada» como refutación del backend; es texto antiguo
  de Q4.

## Pruebas

**`verificar_propagacion_null_intervalo.py`** (nueva hoja de la cadena), `PropagacionNullIntervaloTests`, 9 pruebas:
- **Candidatos grabados** (E3a, V2 y H1, con su esquema): lo que recibió el revisor era `unknown` con el motivo
  antiguo; ahora es `verified`, `interval_literal`, `residual_excluded`, con 2 ramas y la etiqueta `context` sin
  cambio. El 1.er candidato de la manual 2 también.
- **Formas ya aceptadas, sin cambios:** la forma booleana (V1 y la reparación de V2) y las plantillas de reparación
  explícita (E3a y H1).
- **Formas acreditadas:** los 7 operadores, el literal a la izquierda y `… IS TRUE`. Los números conservan su
  comportamiento.
- **Siguen `unknown`:**
  - NOT, OR al mismo nivel y COALESCE del CASE;
  - IS DISTINCT FROM e IS NOT NULL;
  - comparación con una columna, cast `'8 hours'::interval`, `INTERVAL '8' HOUR` y una función;
  - aritmética tras el literal o sobre el CASE;
  - literales `E''`, `U&''` y `$$`;
  - una rama no reconocida (COALESCE en la rama).
- **Residuo no NULL:** no genera entrada.
- **Alcance:** un CASE con guardas incompletas también sale `verified`, porque el hecho no juzga las guardas; ningún
  código determinista consulta `null_propagation`.

**Resultados:**
- **Regresión completa:** **1305 pruebas, 1268 OK, 37 archivadas y 0 fallos**, sin ajustar fixtures.
- **Mutantes, uno a uno:**

| Mutante | Resultado | Motivo |
|---|---|---|
| M1a, sin INTERVAL | matado (13) | |
| M1c, cualquier token como constante | matado (13) | |
| M1d, sin filtro positivo | matado (4) | |
| M1b, cualquier cadena tras INTERVAL | **equivalente** | el tokenizador separa `E`/`U&` y `$$…$$` no acaba en `'` |
| M1e, `IS` como operador | **equivalente** | en SQL válido `IS` nunca va seguido de una constante |

**Arneses:**
- `prueba_validacion_http_offline.py`: 23/23, con un ajuste justificado: `seguimiento_r6` comprobaba que la referencia
  vigente era r6; ahora es r7 por M1, y la prueba conserva la comprobación del diff r5 → r6.
- `codigo.py`, `verificar_arranque.py` e `INSTRUCCIONES.md` exigen r7.
