# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

An academic prototype for a UNIR master's thesis (TFM) called "NovaCorp Knowledge Assistant". Users ask questions in natural language. The system answers them by combining three sources: RAG over Confluence pages, Monday.com boards, and read-only SQL against simulated operational data (projects `atlas`, `boreal`, `cobalto`) in PostgreSQL. The code, comments, prompts, log messages and the README are all in Spanish, so follow that convention.

Stack: FastAPI backend, React 19 + Vite + TypeScript frontend, PostgreSQL 17 with pgvector (Docker), and local `BAAI/bge-m3` embeddings (1024 dimensions). The default OpenAI model is `gpt-5.4-mini`; the validated configuration runs rule extraction, rule checking, SQL generation and synthesis on `gpt-6.1-sol` through environment variables (see "Documentary rules"). Every call goes through `client.responses.parse(..., text_format=<PydanticModel>)`.

## Commands

Run all commands from `prototype/`. The environment is Windows with PowerShell, using the venv at `.venv`.

```powershell
docker compose up -d                              # Postgres on 127.0.0.1:5433 (needs POSTGRES_PASSWORD in .env)
python -m scripts.init_vector_schema              # knowledge_chunks + pgvector
python -m scripts.init_operational_schema         # public.* (atlas, boreal) and support.* (cobalto)
python -m scripts.init_sync_schema                # confluence_sync_pages
python -m scripts.create_monday_semantics_table   # creates schema assistant_config + monday_board_semantics
python -m scripts.create_monday_pending_queries_table   # needs assistant_config to exist already
python -m scripts.create_conversation_turns_table       # idempotent; exit 2 if an existing table is incompatible
python -m scripts.create_documentary_rules_tables       # idempotent; exit 2 if incompatible; run before starting the code
python -m scripts.backfill_page_structure [--aplicar]   # structures of already synced pages; dry run by default
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
cd frontend; npm run dev | npm run build | npm run lint   # API base: VITE_API_BASE_URL, default http://localhost:8000
```

`scripts/create_conversation_turns_table.py` creates `assistant_config.conversation_turns`, which `conversation_context_service.py` reads and writes. Records: `docs/revisiones/CONVERSATION_TURNS/`.
- Columns: `id` identity, `conversation_id`, `payload` JSONB and `created_at` with default `now()`, plus the index `(conversation_id, id DESC)`.
- An existing table is checked for compatibility. If it is incompatible, the script reports the problems and changes nothing.
- If the table is missing, history loading fails: the orchestrator continues with `status: "unavailable"`, and saving a turn fails with a notice appended to the answer.

At startup, `backend/main.py` loads BGE-M3, embeds a warm-up query and checks that it returns 1024 dimensions. Only then does it publish the `OrchestratorService` in `app.state`. CORS allows only `GET` and `POST` from `localhost:5173` and `127.0.0.1:5173`.

### Tests

There is no pytest configuration. Tests come in two kinds:

- **`verificar_*.py` (repo root):** cumulative `unittest` regression suites.
  - Each suite does `from verificar_<previous> import *`, which pulls the previous suite's `TestCase` classes into its own namespace. Running the newest leaf (the one no other file imports, currently `verificar_propagacion_null_intervalo.py`, 1305 tests) runs the whole chain.
  - There is no `prototype/.venv`. The dependencies are installed in the parent directory's `llm_benchmark/.venv`, so run tests with `..\.venv\Scripts\python.exe`.
  - Importing the services runs `load_dotenv()`, which loads `.env`. The suites never use its credentials, because every external client is mocked.
  - `docs/revisiones/E5_R1/herramientas/run_offline.py` runs a suite without loading `.env` and blocks non-loopback network access. Usage: `..\.venv\Scripts\python.exe -I docs\revisiones\E5_R1\herramientas\run_offline.py . <script.py>`. `run_all_verificar.py` in the same folder runs every `TestCase` in the `verificar_*.py` files exactly once.
  - OpenAI, Monday, Confluence and `get_connection` are replaced with `Mock` or in-memory SQLite. Services are built with `Cls.__new__` so their `__init__` (OpenAI client, BGE-M3) never runs.
  - `verificar_aclaraciones.load_code()` extracts functions, classes, assignments and `PROMPT += ...` blocks from `backend/app/services/*.py` **by name, using the AST**. Renaming or moving a module-level function, class or prompt constant can break these tests even when the imports still resolve.
  - When you add a suite, chain it to the current leaf, and give its `TestCase` classes names unused by earlier suites: `import *` lets a later class with the same name hide the earlier one, silently dropping its tests from the chain (compare the chain count with `run_all_verificar.py`).
  ```powershell
  ..\.venv\Scripts\python.exe verificar_propagacion_null_intervalo.py
  ..\.venv\Scripts\python.exe verificar_reparacion_explicita.py ExplicitRepairTests.test_compiled_repair_executes_on_edge_cases_with_correct_totals
  ```
- **`scripts/test_*.py`:** manual scripts, run as modules, for example `python -m scripts.test_planner`. Many of them call real Postgres, OpenAI, Confluence or Monday. The `_mock` suffix suggests a mocked script but doesn't guarantee one, so read a script before you run it.

### Dangerous scripts

- Running `seed_operational_data` resets the operational data.
- Running `embed_confluence` deletes every Confluence chunk before it rebuilds them. Do not use it for incremental updates; use `POST /api/confluence/sync` instead, which runs `sync(allow_deletions=False)`.
- The Monday `import_*` / `migrate_*` / `export_*` / `finalize_*` scripts can change remote boards.
- Never run `docker compose down -v`, because it deletes the database volume.

## Request flow (`backend/app/services/orchestrator_service.py`)

`POST /api/query` (`api/query.py`) creates a `conversation_id` if the request has none and calls `OrchestratorService.ask(...)`. Error handling:
- `InvalidClarificationReply` becomes HTTP 409.
- OpenAI errors become `status: "failed"` (via `openai_error_service.classify_openai_error`).
- Anything else becomes HTTP 500.

`ask()`:
1. **Catalog** (`ProjectCatalogService.get_catalog`). On every request, with no cache, it queries Confluence (pages labeled `project-<domain>`) and Monday (boards whose description contains `project-domain: <domain>`) in parallel. SQL capability comes from the static `core/schema_registry.py:SCHEMA_REGISTRY`.
   - A source failure does not break the request. `get_catalog()` returns a per-request `ProjectCatalog` (a `dict` with `.sources`): each source is `available`, `unavailable` (`MondayExternalError`/`ConfluenceExternalError`) or `invalid_configuration` (`MondayConfigurationError`, `ConfluenceConfigurationError`, `CatalogConfigurationError`). Only `classify_source_error` recognises these; anything else propagates.
   - The validator returns `blocked` steps (`source_unavailable`, `source_configuration_error`, `project_unverified`). A partial catalog never proves a project is missing. Blocked steps fail with their cause; dependents get `dependency_failed`; other steps run.
   - Monday metadata failures are recorded in the request's own `metadata_errors` dict. `/pending` and `/confirm` answer a typed 503, and `/execute` blocks the confirmed step. Availability is never stored on shared service attributes. Change record: `docs/revisiones/DISPONIBILIDAD_FUENTES/`.
   - Classification:
     - A deleted or inaccessible board raises `MondayResourceNotFoundError`; a project with no board raises `MondayProjectNotFoundError`, which is still a `ValueError`. Both map to `resource_not_found`, and the step error is `source_resource_not_found`.
     - HTTP 401/403 map to `invalid_configuration`, 404 to `resource_not_found`, and timeouts, connection errors, 429 and 5xx to `unavailable`.
   - Latency is not isolated: `get_catalog()` waits for both discoveries.
     - The figures are per-call budgets, not a proven total: about 93 s per Monday GraphQL call that times out (3 attempts × 30 s, plus 1 s and 2 s waits) and about 30 s per Confluence request.
     - With Confluence down, domain `rag_search` is blocked even if locally indexed documentation exists.
     - Still open: GraphQL errors returned with HTTP 200, and `dict(ProjectCatalog)` losing `.sources`.
   - `verificar_inyeccion_fallos.py` runs the real connectors with the failure injected only in the test process's HTTP transport. Test-injected failures never count as real validation. Resume notes: `docs/revisiones/REANUDACION.md`.
2. **Context** (`load_conversation_context`): the last 4 turns. Then `resolve_clarification_reply` turns a numeric, exact-label or "ninguna" reply to a pending clarification into the chosen option.
3. **Planner** (`PlannerService.plan_with_metadata`):
   - It first runs `conversation_scope_review_service.review_scope`, an LLM call that classifies the turn as new request, same selection, change of selection or unclear. That call only happens when there are filters or criteria from a previous turn.
   - It then produces a `QueryPlan` (`models/planner_models.py`). When a clarification is pending, the output format is `PendingClarificationPlan`, where `resolved_question` is required.
   - The plan's `status` is `ready`, `missing_capability` or `clarification_required`. Its steps use the tools `rag_search`, `monday_search` or `sql_query`, with `depends_on` between steps.
   - Monday metadata is lazy (`LAZY_MONDAY_METADATA = True`). If the plan needs it, the planner fetches it and replans.
   - For a `ready` plan with no pending clarification, `correct_sql_fragments` validates each SQL `user_fragment` with `normalize_user_fragment`. If one is missing or not literal, one correction asks only for those fragments and applies only literal ones; steps and dependencies cannot change, the backend never assigns the question itself, and valid plans add no call. It logs `[PLANNER SQL FRAGMENT CORRECTION]`. It is tested offline only and has not fired in a real run. Record: `revision_18/integracion/fragmentos_planificador/`.
4. `_normalize_plan_identity` drops exact duplicate steps and rejects inconsistent IDs or dependencies. Without a pending clarification, `resolved_question` is discarded, and the literal question remains the authority.
5. **SQL analysis state** (`_prepare_sql_steps` → `AnalysisStateService.resolve`):
   - Each `sql_query` step must have a `user_fragment` that appears literally in the question.
   - The service resolves exactly one *scope* per step (population plus criteria, each criterion with `origin` `user` or `documentation`), using an LLM, a backend review and one correction attempt.
   - One SQL step, one base population: attributes of related entities that only show, group or label records are `kind=output` of the executed scope. `SINGLE_POPULATION_ERROR` fires when `execute_scope_ids` does not have exactly one scope. `unexecuted_output_scope_error` covers a non-executed scope holding output keys: the correction names the scope, entity and keys and gives both alternatives, with a structural instruction instead of "Corrige la extracción de la cita". Nothing merges scopes automatically. Records: `revision_18/integracion/poblacion_unica/`, `diagnostico_ambito_salida/`.
   - `bind_analysis_criteria` appends to `step.query` a block `CRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:` followed by the scope JSON on the last line. `text_to_sql_service.build_sql_request_payload` later parses that block back out.
   - A criterion with `origin=documentation` requires a `rag_search` dependency or stored evidence.
   - `merge_analysis_change` validates each scope `entity` against the domain's tables in `SCHEMA_REGISTRY` and stores the canonical `schema.table`. A name without schema is resolved only if it matches exactly one authorized table; ambiguous or unauthorized names raise an error, which gets the usual single correction.
   - Each `evidence_quote` is one contiguous literal span of the question (`USER_TEXT`); a rejection names the key, kind and rejected quote (`normalize_evidence_quote(..., key, kind)`, `QUOTE_RULE`), and an instruction in several parts is quoted with its real contiguous span or as one key per part of the same kind. Record: `docs/revisiones/ETIQUETAS_SALIDA/revision_14/citas_salida/`.
  - `population` identifies the entity (it may use the registry description or the context); it must not invent restrictions:
     - In structured SQL, a condition inside `population` must quote the user's `evidence_quote`, never its `statement`, and it cannot assert a value the user negated.
     - `identification_population` is only a lexical guard: content words must come from the request, the context, or the entity's registry identification.
     - The explanation lists only criteria that execute conditions.
     - An exclusion or negation inside a new or changed `population` is rejected during state preparation (`assert_population_without_exclusion`), so the interpreter gives it its own key.
     - The structured format (generation and repair) only accepts the current contract's keys, and compile messages only ask the repair for things it can do.
     - Record: `docs/revisiones/POBLACION_CATALOGO/`.
   - Each `CriterionChange` declares `kind`. `membership` changes which records belong to the selection and is kept across turns. `output` covers order, number of rows shown, columns, grouping or format for the current request only:
     - It is stored in `state["request_output"][scope_id]`, never in `criteria`, and it never enters the bound scope JSON.
     - It reaches SQL through the step query, because its `evidence_quote` is literal in the fragment. `bind_analysis_criteria` rejects the plan if it isn't.
     - Only the current turn's output is stored. The interpreter and reviewer see the previous turn's output as `previous_request_output`, as a reference that a follow-up may promote to a `membership` subset only when it refers to the records shown (its numbers are then accepted by `validate_numeric_change`).
     - A ranked subset the user defines explicitly for later queries is `membership`. Coverage lives in `verificar_salida_peticion.py`; the change record is in `docs/revisiones/SALIDA_PETICION/`.
   - Failures are recorded in `step.preparation_error` and reported per step, while `ScopeClarificationRequired` turns into a clarification for the user.
6. **Plan validation** (`PlanValidatorService.validate`) is deterministic: it checks the domain and capability of each step against the catalog. `rag_search` steps with `domain=None` are general documentation.
7. **Monday confirmation:** `resolve_monday_plan_filters` resolves each filter to `column_id`/`label_ids` using the board's technical metadata plus the business rules stored in `assistant_config.monday_board_semantics`. If anything is ambiguous, the plan is stored with `create_pending_query` and the response is `confirmation_required`. The frontend then calls:
   - `GET /api/monday/pending/{id}`
   - `POST .../confirm`
   - `POST .../execute`, which runs `resume_confirmed_query`. That function revalidates the plan and the board before reusing `_execute_validated_plan`.
   - Column matching goes through `monday_concept_resolver.resolve_requested_column`, used by the literal label, business rules, clarification and the pending payload alike.
     - Names are normalized the same way everywhere, and the match must be unique.
     - Statuses: `option_column`, `unsupported_column_type`, `column_not_found` or `ambiguous_column`.
   - A filter on a non-option column, or on a missing one, resolves to `unsupported_filter`. Several matches resolve to `ambiguous_column`.
   - Precedence: `invalid_configuration`, then `unsupported_filter`, then `ambiguous_column`, then `clarification_required`.
   - `_execute_monday` raises `MondayFilterNotExecutable`, which `_classify_step_error` exposes with that type and `service=monday`. This is a controlled step failure, not an HTTP 500.
   - `MondayFilterPreparationError` from the payload becomes a controlled step failure in `ask()`.
   - The change record is in `docs/revisiones/FILTROS_MONDAY/`. The backend closure inventory is `docs/revisiones/CIERRE_BACKEND.md`.
8. **Execution** (`_execute_validated_plan`): steps run sequentially in plan order. A step whose dependency failed is `skipped`, and the results of its dependencies are passed in as JSON (`dependency_context`). Errors are classified as `sql_compilation_error`, `timeout`, `external_service_error`, `tool_execution_error`, `dependency_failed` or `analysis_preparation_failed`. The three tools:
   - `rag_search` → `RAGService.search(top_k=5)`: pgvector cosine search filtered by `domain = X OR domain IS NULL`, similarity ≥ 0.50. It adds metadata matches (`document_reference_parser`: attachment, sheet, page, slide) and neighboring chunks from the same page.
   - `monday_search` → `MondayService.search_by_column_filters` when there are filters, otherwise `MondayService.search` (lexical scoring).
   - `sql_query` → `SQLService.ask`, described in the next section.
9. **Synthesis** (`SynthesisService.synthesize`): an LLM writes `SynthesisGeneration`. The `used_evidence_ids` must exist in the evidence index; otherwise there is one correction attempt and then a `SynthesisEvidenceError`. When some steps failed, synthesis only sees the successful ones, and the orchestrator appends a "Información pendiente" section and sets `evidence_sufficient = False`.
   - **`evidence_sufficient`** means the evidence fully answers every requested operation. The model declares one `operations` entry per operation: literal `request_quote`, the `evidence_ids` it needs, `requires_full_tool_result` and `resolved`.
   - `_assess_sufficiency` can only lower the value, recording internal `insufficiency_causes`: `retrieval_limit`, `completeness_unconfirmed`, `unresolved_operation`, `unlinked_result`, `unanswerable_part`, `failed_step` or `model_judgment`. A truncated result only affects operations that need the full tool result. Every query that produced evidence must be linked to some operation.
   - `_generation_issues` gets one correction attempt and then raises `SynthesisEvidenceError`. It rejects non-literal quotes and unknown ids.
   - The synthesis correction lists `answer_values`: every value in the answer that needs a claim, from the same extractor (`_answer_values`).
     - Identifiers include typographic hyphens and digit-first codes (`2001-FAC`).
     - Record: `docs/revisiones/SINTESIS_IDENTIFICADORES/`.
   - Temporary opt-in diagnostic for D20: `SYNTHESIS_CLAIMS_DEBUG_DIR` (process env only, never `.env`) appends to `synthesis_claims_debug.jsonl`, per correction attempt, the body, extracted `answer_values`, `value_claims`, defects and the correction JSON; no prompts, evidence, rows, question or history. The correction does not receive the previous body or claims, and attempt-2 positions refer to the new body. Record: `docs/revisiones/SINTESIS_IDENTIFICADORES/diagnostico_declaraciones/`.
   - A claim with no recognized value (a status, a name) never covers an answer value. It is accepted only as `evidence_value` whose cited field holds exactly that text (equal cell or Monday field; literal in a document fragment); any other word claim (other text, row or field, uncited evidence, `question_parameter`, `derivation`) is rejected as `claim_not_single_value`. The correction's `value_claim_granularity` lists only rejected claims. Record: `docs/revisiones/SINTESIS_IDENTIFICADORES/declaraciones_palabras/`.
   - It also checks `value_claims`: every number, date or identifier in the answer must declare its source, as `evidence_value` (a field of cited evidence: SQL column, Monday field, `result_summary.<campo>` or fragment `text`), `derivation` (`sum`/`difference`/`percentage`, recomputed by the backend) or `question_parameter`. Tokens are typed: dates, times, identifiers and signed numbers stay distinct.
   - This is a **limited** check. It verifies the declared field, calculation or parameter, but not that the sentence attributes the value to the right entity or metric.
   - Every synthesis correction logs `[SYNTHESIS CORRECTION]` with `attempt`, `outcome` (`retry`, `corrected`, `accepted_with_defects` or `rejected`) and `defects` as `{code, refs}`. Refs are positions, `evidence_id`, `step_id` and field names; they never include answer or row values.
   - Conversational continuity uses the internal `context_reliable` flag (success with no failed steps), which is stored in the turn payload. It does not use `evidence_sufficient`. Neither field is part of `QueryResponse`.
   - The change record is in `docs/revisiones/EVIDENCE_SUFFICIENT/`.
   - A result summary without `evidence_id` (Monday) is not citable. It lists its `evidencias_citables`; its fields are cited as `field=result_summary.<campo>` through one of them. A `value_claims.text` holds exactly one value (figure, date, time or code with digits), so names, statuses and labels are not values (a declared word only passes under the exact-field rule above). The correction adds `step_evidence_ids` and `value_claim_granularity` (`values_found`). Change record: `docs/revisiones/LISTADO_MONDAY/`.
10. `_remember_turn` saves the turn (plan, `analysis_state`, `pending_clarification`, a summary of the executions) to `conversation_turns`.

## SQL subsystem

`SQLService.ask` → `TextToSQLService.generate`:
- When there is a scope, the LLM also does `review_documentary_predicates` and `plan_requested_output`.
  - `review_documentary_predicates` uses the same per-mode structured contract as the operation review (`universal`/`unavailable`: no columns or selection keys; `selection`: at least one eligible active criterion; `row_dependent`: at least one column, no selection keys) and keeps its deterministic checks. It only classifies how the documentary target applies; a per-row measurement formula (e.g. by status) is enforced later by the SQL, the CASE barrier and `formula_checks`. Rejections log `[SQL PREDICATE REVIEW REJECTED]` (reason, key, mode, lists; no document text); any failed step logs `[ORCH STEP ERROR]` (exception class and classified type, no message). `create_model` variants must pass field descriptions explicitly or they are lost. Record: `docs/revisiones/ETIQUETAS_SALIDA/revision_9/`.
- The generation result either contains a `structured_query` (`models/sql_models.py`), which `structured_sql_service.compile_structured_query` compiles, or full SQL.
- Simple counts are required to use `structured_query`.

Then `_execute_checked` validates:
- `sql_validator.validate_sql`: a single `SELECT`/`WITH` statement, no forbidden keywords, and only tables authorized for the domain in `SCHEMA_REGISTRY`. Relations are extracted by lexemes (`relation_references`): every position after FROM/JOIN/comma in a FROM list/TABLE/INTO must resolve to `schema.table` (quoted or not), a CTE visible at that position, or a parenthesized subquery (only if it starts with SELECT/WITH/VALUES/TABLE; any other `(` is a parenthesized join tree whose first relation is resolved, nested too; a comma at its own level blocks); unqualified non-CTE names, 3-part names, functions in FROM and unparsable SQL are blocked (no search_path trust). Record: `docs/revisiones/AUTORIZACION_TABLAS/`.
- `sql_semantic_validator_service`, which uses the LLM: `validate_sql_operation` for the structured path, `validate_sql_semantics` for full SQL. Both check criteria, documentary applicability and formulas, and `assert_documentary_case_residuals` structurally rejects incomplete `CASE` expressions.
  - Main exemption: the residual-identity form `CASE WHEN col IS NULL THEN '<text>' ELSE col END`, which behaves like `COALESCE`.
    - It must be a whole item of the main projection and its result must not be reused (no alias or position elsewhere, no `DISTINCT`).
    - It does not prove the explicit branch is mere presentation; the barrier has never validated explicit branches. Record: `docs/revisiones/ETIQUETAS_SALIDA/`.
    - Also exempt (null-key label with a related column, E6 I3): `CASE WHEN t.key IS NULL THEN '<text>' ELSE a.col END` when `a` is declared once in a main-level `LEFT [OUTER] JOIN` over a named relation whose `ON` is exactly `a.x = t.key` (key qualified by another relation). It labels exactly the null-key rows; a non-null key without a related row (or a null related value) yields NULL, as projecting `a.col` would. A null key is not equivalent to a missing related row: only a validated FK rules that out. A qualified name (`a.col`) never counts as reuse of the output alias. Record: `docs/revisiones/ETIQUETAS_SALIDA/revision_4/` (`SEMANTICA.md`, `VALIDACION_MANUAL.md`).
  - The barrier reports every rejected `CASE` in one error (prefix `Cobertura estructural no acreditada`), numbered, each with its reason: a null-value label gets the specific cause (outside the projection, inadmissible residual, or reuse naming the alias/position/`DISTINCT`) and is told to keep the label; any other `CASE` keeps the general residual reason. Acceptance is unchanged. `SQLService.ask` logs `[SQL REPAIR FAILED]` with the reason when the single repair is rejected. Record: `docs/revisiones/ETIQUETAS_SALIDA/revision_5/`.
  - In the full-SQL path with a documentary criterion, `validate_sql_semantics` runs the barrier before the LLM criteria review (same call count), so a reviewer error cannot hide it; the rejection joins `Estructura: …`, coverage errors and `Evidencia del revisor: <key>: evidencia no literal del SQL.` A non-literal reviewer citation still rejects and still consumes the single SQL repair (open decision, `docs/revisiones/ETIQUETAS_SALIDA/revision_6/`).
  - `COALESCE(<expression containing CASE>, …, <non-NULL value>)` is rejected as a residual.
  - (The documentary review details from revision 13 to 16 in this item are superseded by revision 17, described at its end.) `validate_sql_operation` adds `verified_facts` (`sql_operation_facts_service.operation_facts`) to the operation-review contract: `grouping_identity` (GROUP BY lineage through direct projections, over one table or chained through earlier CTEs, to an authorized FK; JOIN cardinality `to_one`/`to_many`/`unknown`; `keeps_unmatched_in_join` (LEFT JOIN) separate from `keeps_unmatched_in_result` (true only if no later WHERE conjunct, inner join, HAVING or LIMIT can drop the unmatched rows for lacking a relation — not that they survive any filter on the left table; false if one surely does, and a later inner join counts only when its whole ON is a single simple comparison on an alias column; null otherwise, e.g. `ON … OR a.id IS NULL`)), `ordering_context` (`presentation_only` unless LIMIT/OFFSET/FETCH/DISTINCT ON select rows) and `filter_contexts` (a boolean CASE with FALSE/NULL residual is `positive_filter` only when every use is a WHERE conjunct `expr`/`expr IS TRUE` with no OR at that level). Facts are advisory except for two exact proofs (revision 12): the reviewer returns typed `issues` (`aspect`, `entity`, `reason`; untyped `errors` always block) and a `claim` on rejected `formula_checks`. `_identity_proof` (verified GROUP BY key of that same entity, `output_dedup=[]`) refutes only `identity_merge`/`preserved=false` for that entity; `_missing_data_proof` (every `filter_contexts[].null_propagation` verified, no branch column used elsewhere, reviewer `branches` verified, one documentary criterion) refutes only `missing_data` with `claim=missing_not_excluded`. Nothing refutes `inconsistent_data` (undefined in the docs) or any other aspect; each resolution logs `[SQL OPERATION CONTRADICTION RESOLVED]` with its proof; `valid=false` with no refuted defect still blocks. Unsupported constructs give `status=unknown`; analysis failures never block. Ordering (Q3, option B): the output plan declares `ordering` (`explicit`/`implicit_selection`/`none_by_interpretation`/`undetermined`); `ordering_request_service.ordering_decision` keeps `explicit`/`implicit_selection` only with literal current-question evidence and `none_by_interpretation` always as `basis=llm_interpretation`, demoted to `undetermined` by ordering terms, ordering words in the current output, any previous `request_output`, or missing context (the orchestrator records per-step context: `@ordering_context_scope` on `ask`/`resume_confirmed_query`, `step_ordering_context` around `SQLService.ask`; never in prompts or the scope JSON). A typed `ordering` issue (separate from `presentation`) is resolved only with that interpretation, `presentation_only=true`, no row-selecting clauses, claim `order_not_respected`/`unrequested_order` and no `request_quote`; it logs `[SQL OPERATION RESOLVED BY INTERPRETATION POLICY]` (`resolution: interpretation_policy`, not a proof). `inconsistent_data`: option I2 (clarify the documentation; proposal in `revision_12/propuesta_documentacion_sla/`), no rule in code. Records: `docs/revisiones/ETIQUETAS_SALIDA/revision_11/`, `revision_12/`. Revision 13: documentary citations in the operation review are references `{fragment_id, fragment_hash, sentence_from, sentence_to}` to numbered units of the received fragments (`documentary_reference_service`; foreign, stale, out-of-range or empty refs rejected; text rebuilt exactly), replacing `document_quotes` there (the predicate review still uses literal quotes). Each documentary check lists `conditions` (aspect incl. `calculation`, status implemented/not_implemented/not_applicable/undetermined, `sql_lines`) and `non_condition_refs`; not_implemented/undetermined block with the exact text, a verified aspect needs its conditions, and every unit of a fragment used for conditions must be classified (text coverage). `[SQL DOCUMENTARY CONDITIONS]` logs text coverage, `extraction_exhaustiveness: not_demonstrated` and provenance-only implementation separately. P4a: when the deterministic barrier rejects a candidate, the available call is the documentary operation review (`barrier_checked=True`), not the criteria review, so the single repair gets structural and documentary defects; same calls. Test helper `soporte_citas_sql.with_document_refs` never auto-classifies units as non-conditions. Records: `revision_13/`. Revision 15 (run `0d0961024c71`): text coverage is positional (`fragment_overlap`: exact suffix/prefix ≥ `MIN_OVERLAP` characters between fragments of the same page; a cut unit is covered by the whole unit of the other fragment, never the reverse; equal text elsewhere covers nothing); a valid=false applicability check still runs the condition checks and logs them; a rejected aspect with no not_implemented/undetermined condition is `Revisión contradictoria` (still blocks); `rejection_message` lists defects attributed to the SQL first and review-output defects (references, coverage, contradictions) apart under «Revisión no concluyente»; `verified_facts.temporal_context` gives the PostgreSQL semantics of current-time functions (CURRENT_TIMESTAMP/now() = start of the executor's read-only transaction), that the executor does not fix the session time zone, and each naive timestamp reference with or without `AT TIME ZONE` (advisory). The null-label barrier reports every reason of one label (form and reuse). Records: `docs/revisiones/ETIQUETAS_SALIDA/revision_15/`. Revision 16 (real pilot, phase 1 failed): with documentary fragments, each mode variant requires `unit_classification` (one required property `fragment_<n>.u<k>` ∈ {condition, non_condition} per unit of every received fragment, one shared model with descriptions on the models so the strict schema is not inlined per variant) and `non_condition_refs` must be []; the backend checks positional coherence (a condition unit outside every condition, a unit inside a condition marked non_condition, overlap copies) and that no formula check cites non_condition units — all review defects that block. `null_propagation` is also verified through a single consumer CTE (only reader, single relation, all uses inside it) and with `AT TIME ZONE '<literal>'`. Test fixtures of the old contract go through `soporte_citas_sql.with_unit_classification` / `validating` (rule M16: omitted unit -> 'condition' without breakdown, never 'non_condition'). The pilot harness is `docs/revisiones/ETIQUETAS_SALIDA/revision_16/piloto/piloto.py` (refuses to call without `--autorizado`). Records: `revision_16/`. **Revision 17 (A+B, supersedes the documentary parts of revisions 13–16 above; not yet validated with the real LLM):** the operation review's documentary contract is `documentary_rule_checks` (`DocumentaryRuleCheck`: `key`, `evidence` = `[{evidence_id, sql_lines}]`, `units` = one required `UnitDecision{status, evidence_ids, reason}` per unit `fragment_<n>.u<k>` of every received fragment, `summary`; `mode`/`applicability_columns`/`selection_criterion_keys` only when no prior predicate review exists). It replaces `documentary_applicability_checks`, `conditions`, `unit_classification`, `non_condition_refs`, `formula_checks` and the per-aspect verdicts (aspects are no longer part of the contract). `_documentary_rule_errors` decides deterministically: `not_implemented` blocks as an SQL defect with the exact text; `undetermined`, `not_applicable` without reason, `implemented` without resolvable evidence (`resolve_sql_refs`), different decisions on exact overlap copies (`overlapping_units`) and no `implemented` unit block as review defects. Applicability is taken from the predicate review when it exists and re-checked against the final SQL (row_dependent columns must be authorized executable tokens; selection keys must be current scope criteria other than `population`, `output` and the criterion itself; universal has neither); it does not prove the SQL applies the documented value — only the units do, and their correctness depends on the reviewer. B1: the criteria review only covers `origin=user` criteria (`documentary_criteria_reviewed_elsewhere` in its contract; a documentary key in its output is an unknown criterion); a documentary criterion is verified only by its mandatory rule check ("Falta una revisión exacta de aplicabilidad por criterio documental" otherwise). Q4 (`_missing_data_proof`) is retired; Q2 (identity proof) and Q3 (ordering policy) remain. Old-contract fixtures and recorded real outputs go through `soporte_citas_sql.to_rule_checks` / `validating` (rule M17: errors preserved; omitted or unbroken-down units -> `undetermined`, never `non_condition`; rejected criteria checks kept). Negative controls: `revision_17/herramientas/mutantes17.py` (copies the repo, runs an unmutated baseline first). Records: `docs/revisiones/ETIQUETAS_SALIDA/revision_17/`. After the real failure of `ejecucion_5` (the reviewer denied date rules that lines 15–23 implement, contradicting its own evidence), options 1 and 2 were added: `verified_facts.row_filters` (advisory, `_row_filters`) inventories every WHERE, ON/USING, HAVING and aggregate FILTER per level (CTE with `consumed` true/false/null, main query, subquery, set-operation branch) as an `and`/`or`/`not`/`group` tree of exact-text leaves with lines plus the clause/join `effect` (a LEFT JOIN ON never discards left rows); it never splits inside CASE or BETWEEN, keeps subquery conditions in their own level, and gives `status=unknown` when it cannot reconstruct the text (LATERAL, WITH RECURSIVE, unbalanced or empty parts); it is structure, not proof. A `not_implemented` unit is an SQL defect only with resolvable `evidence_ids` (the examined code) and a non-empty reason; otherwise «Negación documental sin evidencia SQL verificable» is an inconclusive-review defect that still blocks. Real recorded outputs are pinned by SHA-256 (`R17NegationEvidenceTests`). Diff: `revision_17/implementacion/OPCIONES_1_2.diff`. Snapshot base for later diffs: `revision_17/estado/` (`herramientas/instantanea.py diff`). Phase 1 of `ejecucion_6` (real, authorized) also failed: SQL 1 accepted, SQL 2 rejected without the accredited reason (missed the absent line, generic evidence, two false negations it had affirmed for SQL 1); all pilot calls ran with reasoning effort `none` (default). No further adjustments: design/model alternatives with costs in `revision_17/README.md` §15-16. Comparison M1 (reasoning effort `medium` added only by the harness `revision_17/comparacion_m1/comparar_m1.py` to the two reviewer calls, 3 repetitions per SQL without stopping, ≤ 30 calls, `max_output_tokens` 32000, ≤ 2.20 USD; frozen requests must match byte for byte except `criterion_checks`) was run once (§18, 29 calls, 1.39 USD): correct SQL accepted 1/3, SQL 2 defect detected 2/3 and wrongly accepted 1/3, SQL 3-5 detected 3/3; a reviewer comparison, not a full-flow validation (E6 still pending). M1 fails the acceptance criterion; design/model alternatives (stronger documentary reviewer, rule extraction separated from checking, bounded scope with human review) and a two-arm decision experiment (≤ 6.00 USD, not authorized) are in §19. Arm B (per-rule check of a closed, human-approved list of 36 rules of page 524330 v6, one call per SQL, ≤ 15 calls, ≤ 1.60 USD) is prepared in `revision_17/brazo_b/` but not run; it refuses to call without `aprobacion.json` (§20). Regenerated in §22: R25-R28 context from the original v6 HTML structure (lost by ingestion), page v6 only, consequences backed by read-only counterexamples (`brazo_b/contraejemplos_sql3.py`). Run once (§23): stopped after round 1 (2/5 pass, 0.30 USD); it detects the SQL 2 and SQL 3 defects but falsely denies R19 (CURRENT_TIMESTAMP in UTC) on SQL 1, 2 and 5 and R29 on SQL 2. A model-only experiment (same arm B requests and contract with `gpt-6.1-sol`, ≤ 15 calls, ≤ 4.50 USD) is run once (§26): round 1 passed 4/5 (no false R19), but SQL 2 falsely denied R29, so it fails. Requirement: the final solution must extract rules automatically from Confluence (structure, context, provenance) with no manually prepared or approved rule lists; the manual list is an experimental reference only. **Revision 18 is implemented and supersedes the documentary contract above: see "Documentary rules (revision 18, implemented)".**
  - The explicit repair template keeps only the two presentation forms the barrier accepts (`presentation_expression_starts`). Any other `CASE` or `COALESCE` is rejected, and always inside branches.

On failure there is exactly **one** `TextToSQLService.repair` attempt. When a predicate depends on row values (`row_dependent`), the repair returns a template with `__formula_N__` placeholders plus explicit branches, and `explicit_case_repair_service.compile_explicit_case_repair` compiles them into `CASE … ELSE NULL END`. Free-form `CASE`/`COALESCE` is rejected.

`sql_executor.execute_read_only_sql` runs `SET TRANSACTION READ ONLY`, sets `statement_timeout` to 5 s, returns at most 100 rows (with a `truncated` flag), and always rolls back. `get_domain_schema` (introspection plus registry) is cached for each request through `schema_snapshot_scope`.

`SQLStructuredQuery.order_by` holds `SQLOrderItem`s with an explicit `column` and a `direction` (`asc`/`desc`). A legacy plain name means `asc` and is never parsed, so a SQL fragment inside a name fails authorization. The repair uses the same restricted format as generation, so it can either fix the structured query or switch to full SQL (`structured_query=null`). `assert_repair_preserves_output` keeps fields, order columns and limit on a structured-to-structured repair. On a switch to full SQL it is only a presence check: fields, ORDER BY, LIMIT, and filter columns after WHERE. The change record is in `docs/revisiones/ORDEN_REPRESENTACION/`.

Values in a structured condition declare `value_source`:
- **`literal`:** figures written in the statement of an `origin=user` criterion. They must equal the statement's digits.
- **`derived`:** a constant fixed by an unambiguous expression in the statement. It needs `derivation` (`meaning`, plus an `expression_quote` that is literal in the statement). The closed lexicon `SEMANTIC_CONSTANTS` in `structured_sql_service.py` checks it:
  - It only allows the value 0, with the operator matching the meaning.
  - It only applies to numeric columns of `origin=user` criteria.
  - Negated or ambiguous expressions are rejected.
- **`documentation`:** values quoted literally from retrieved documents. Only for `origin=documentation` criteria.
- **`null`:** the legacy default. It means `literal` for user criteria and `documentation` for documentary ones.

`build_sql_request_payload` adds `accredited_derivations`: for each `origin=user` criterion, the constant the backend accredits from the statement via `accredited_derivation` (closed lexicon). Generation and repair receive it. A numeric-mismatch compile error repeats it, and the compiler still validates whatever the model returns. `SQLService.ask` logs `[SQL REPAIR CANDIDATE]` before checking a repair.

`SQLService.ask` runs `assert_repair_preserves_conditions` before executing a structured repair. A repair cannot drop a comparison, empty its operand, or turn it into a null check. Coverage lives in `verificar_valores_semanticos.py`; the change record is in `docs/revisiones/VALORES_SEMANTICOS/`.

Adding SQL tables to a project means editing `core/schema_registry.py` by hand. Tables that exist in the database but are not in the registry are not authorized.

## Documentary rules (revision 18, implemented)

Documentary SQL criteria are checked rule by rule against rules extracted automatically from Confluence, with no manual lists. Current code reference: `docs/revisiones/ETIQUETAS_SALIDA/revision_18/integracion/referencia_r7/indice.json`. Status, limits and pending items: `revision_18/CIERRE.md` §0.

- **Page structure:** `confluence_structure_service.structure_from_storage` builds blocks, context and numbered units from the page's storage HTML. It is stored in `assistant_config.confluence_page_structure`, in the same transaction as the page's chunks during sync. `scripts/create_documentary_rules_tables.py` creates the tables (idempotent; exit 2 if incompatible). `scripts/backfill_page_structure.py` fills pages that are already synced (dry run by default, `--aplicar` writes; it leaves chunks and embeddings alone and skips pages whose remote version differs).
- **Extraction and cache:** `documentary_rule_service.rules_for_structure` returns cached rules or extracts them (one correction at most). The key of `assistant_config.documentary_rules` is page, version, `storage_sha256`, `CONTRACT_SHA256` and **model**: a different extraction model means different rows and a new paid extraction. A new page version removes the old structure and rules.
- **Check:** `documentary_rule_check_service.check_rules` makes one call with one required decision per rule (`implemented`, `not_implemented`, `not_applicable`, `undetermined`) and per exhaustive assertion. `decide` validates it deterministically with `resolve_sql_refs`: `not_implemented` with resolvable evidence and a reason is an SQL defect; `undetermined` or an unverifiable reference is a review defect. Both block, and the single repair receives them. The criteria review only covers `origin=user`, and the operation review no longer holds the documentary contract.
- **Unavailable documentation:** with no structure for that version, mixed versions, unverifiable rules or an ambiguity that matters, `DocumentaryUnavailable` makes the step fail in a controlled way, with no SQL repair. It never accepts.
- **`verified_facts.filter_contexts.null_propagation`:** `verified` needs a NULL residual, NULL-strict branches and each use being `value <op> constant` in a positive WHERE conjunct. The constant is a number or `INTERVAL '<plain literal>'` (operators `= <> != < > <= >=`, `STRICT` in PostgreSQL). It only proves that unmatched rows are excluded, never that the WHEN guards implement the rules, and no deterministic code uses it to accept. Other forms stay `unknown`. Record: `integracion/latencia_e6/M1_CAMBIOS.md`.

**Model configuration** (`core/llm_config.py`; read from the process environment at call time, and `load_dotenv()` never overrides process variables). Without these variables every stage uses `gpt-5.4-mini` and sends no `reasoning`, which is **not** the validated configuration, and extraction would write separate rule rows.

| Stage | Variables | Validated value |
|---|---|---|
| Rule extraction | `DOCUMENTARY_EXTRACTION_MODEL` / `_EFFORT` | `gpt-6.1-sol` / `medium` |
| Rule check | `DOCUMENTARY_CHECK_MODEL` / `_EFFORT` | `gpt-6.1-sol` / `medium` |
| SQL generation and repair | `SQL_GENERATION_MODEL` / `_EFFORT` | `gpt-6.1-sol` / `medium` |
| Synthesis and its correction | `SYNTHESIS_MODEL` / `_EFFORT` | `gpt-6.1-sol` / `medium` |
| Planner, state interpreter, predicate review, output plan, criteria and operation reviews | fixed | `gpt-5.4-mini` |

`prueba_frontend/verificar_arranque.py` (under `revision_18/integracion/`) checks the code against the current reference and these variables **in the process environment** before starting a server; it does not load `.env`. Production does not set `max_output_tokens`.

**Real validation on the integrated code:** E6 passed 3/3 over `POST /api/query` with r7 (82-90 s, no second attempt; only one run used the `CASE … > INTERVAL` form that evaluates M1). E3b (grouped SQL, no documentation) passed 7/7 over `POST /api/query` with r7 in one run (28.5 s, no repair). The Atlas listing with its follow-up passed with r6. Reviewer controls detected R24 and R22. Each case ran only a few times, so these are signals, not rates. `integracion/afectacion_casos/AFECTACION.md` records which earlier cases touch which changes.

**Next improvement, not implemented:** M2 (compact reviewer output), in a separate branch, evaluating variant B first (`integracion/latencia_e6/propuesta_m2/PROPUESTA.md`).

## Result size contract (Monday and SQL)

Producers must declare the size of what they return, and nothing downstream infers it.

- **`MondayService.search`** returns:
  - `count`: total matches. The whole board is loaded through cursor pagination before scoring.
  - `returned_count`: items returned. Text searches are cut to `top_k`; the orchestrator passes `top_k=5`.
  - `truncated`.
- **`search_by_column_filters`** returns every match, with `count` equal to `returned_count` and `truncated=False`. `execute_confirmed_monday_query` passes these fields through.
- **`execute_read_only_sql`** (100 rows by default) returns:
  - `row_count` and `returned_row_count`: rows returned. `row_count` keeps its old meaning.
  - `total_row_count`: `None` when the result was truncated. The total is never derived from the returned rows.
  - `truncated`.

  `SQLService.ask` passes these fields through. It never issues an extra `COUNT`.
- **Limits:** `top_k` and `max_rows` must be integers ≥ 1 (booleans are rejected). An invalid limit raises `ValueError` before anything is executed.
- **`execution_scope_service.result_size(tool, data)`** is the single interpretation point. It returns:
  - `measures`: `population_matches` for Monday, `result_rows` for SQL. SQL rows are not population records once `LIMIT`, grouping or aggregation apply.
  - `returned_count`, `total_count`, `total_known`, `truncated` and `metadata_consistent`.

  Completeness comes only from what the producer declares. `truncated` must be exactly `True`, `False` or `None` (checked by identity). An empty result with no metadata is *not* complete. Contradictory metadata (for example a `count` smaller than the items, or `truncated=False` while `count` is larger) sets `total_count` and `truncated` to `None` and `metadata_consistent` to `False`.
- **`SynthesisService._build_evidence`** attaches `result_summary` to Monday and SQL evidence. `SYNTHESIS_SYSTEM_PROMPT` ("TAMAÑO DE LOS RESULTADOS") tells the model how to read it.
  - `truncated=true` proves that more rows or items exist: the executor fetches `max_rows + 1`, and Monday compares its matches with what it returns. A null `total_count` only means the total is unknown.
  - `truncated=null` means completeness is undetermined: the model must claim neither completeness nor that more exist.
  - `returned_count` is what the tool retrieved, not what the answer enumerates.
  - Coverage lives in `verificar_sintesis_truncado.py`. Whether the model actually writes this way can only be checked against real runs.
- **`append_scope`** composes the answer in this order:
  1. the deterministic "Resultados limitados o no confirmados" block (retrieval facts, written once, only when results are partial, unconfirmed or inconsistent). It describes what the tool retrieved, not what the answer lists;
  2. the model body, unchanged;
  3. "Respuesta incompleta", with fixed sentences (`VERIFIED_CAUSE_NOTES`) for backend-verified causes only;
  4. "Criterios aplicados".
- **Option A:** the model body must not state Monday/SQL retrieval limits (partial, more rows, totals, rows retrieved) or the fact that those limits prevent the operation. Business quantities are allowed.
  - Missing information is different: a datum, document or rule absent from the evidence, a part that cannot be answered, or a source that failed. The model must explain it briefly. The reviewer does not extract it, and the correction keeps it.
  - When some Monday/SQL result is not complete, `_review_retrieval_assertions` (an LLM extractor, at most 2 calls per answer) finds such assertions.
  - Quotes must be literal. Any assertion leads to the single synthesis correction; if it persists, `SynthesisEvidenceError`.
  - A reviewer failure never publishes the body.
  - Partial output: if, after the correction, every remaining defect is `retrieval_assertion_in_body`, the body is withheld and `_partial_result` publishes backend-only content (`partial_answer`). It sets `evidence_sufficient=false`, adds the cause `synthesis_withheld` and uses sources from the published facts. The orchestrator reports `error.type=partial_synthesis`, or adds it as a detail of `partial_tool_failure`. Any other defect still raises.
  - Detection depends on the LLM. The change record is in `docs/revisiones/REDACCION_RECUPERACION/`.
  - An optional local diagnostic is enabled only when the process starts with `SYNTHESIS_DEBUG_DIR`. It is off by default and must never be set in `.env`. When on, it appends to `synthesis_debug.jsonl` the candidate body and the reviewer's quotes and kinds for each attempt, with no prompts, evidence, rows or credentials. Keep that directory outside version control.
- **Diagnostic log:** `SynthesisService._log_result_size` prints one `[RESULT SIZE]` line per Monday or SQL result that has a summary. Each line holds `step_id`, `tool`, `domain` and the exact `result_summary` sent to synthesis. It never logs rows, items or documents, and keep it that way. `not_answerable` results, failed steps and RAG produce no line.
- Test fixtures that imitate a tool result must include these fields, as `verificar_resultado_sql_vacio.sql_result` does. Coverage lives in `verificar_tamano_resultados.py`.
- Change record, isolated diff and real-data checks: `docs/revisiones/E5_R1/`.

## Confluence ingestion

`POST /api/confluence/sync` → `ConfluenceSyncService.sync(allow_deletions=False)`:
- Changes are detected by version in `confluence_sync_pages`.
- `sync_page` (with retries) extracts the page text, the attachments (PDF, Office files, text) and image descriptions, then chunks and embeds them.
- `replace_page_chunks` replaces each page's chunks in `knowledge_chunks` transactionally, and the page structure is saved in that same transaction, so sync fails if the revision 18 tables are missing. Syncing a changed page was tested on an isolated database only, not with a real Confluence change.

## Conventions

- Files with names like `* OLD.py`, `* OLD OLD.py`, `* backup.py`, `App OLD.tsx` or `api OLD.ts` are stale manual snapshots. Nothing imports them. Do not edit them, and ignore them in searches.
- Use absolute `backend.app...` imports, which assume `prototype/` is the working directory. Configuration comes from `.env` (via `load_dotenv` in the connectors, the vector repository and the LLM services).
- Diagnostics go out as `logger.warning`/`print` with prefixes such as `[ORCH]`, `[PLANNER]`, `[RAG PERF]` and `[SQL ...]`. `performance_service.measure_stage` prints `[PERF]` JSON lines (trace, stage, ms) for each stage.
- Literal quotes go through `literal_quote_service`, never ad-hoc `in` checks:
  - `USER_TEXT` (user text) tolerates whitespace, case (only with a unique span), wrapping quotes and `¿…?`;
  - `DOCUMENT` (retrieved documents) keeps case;
  - `MODEL_TEXT` (model text) tolerates whitespace only;
  - none allows paraphrase, accent or punctuation changes, or a figure inside a larger number;
  - `find_literal` returns the exact source span;
  - SQL reviewers do not quote SQL text: they return `sql_lines` references (`candidate_id`, `line_from`, `line_to` as strict ints, and `code`) to the numbered lines of the exact candidate they receive (`sql_candidate`: id from the SHA-256 of the text, so references go stale after a repair). `code` is the executable expression relied on; `resolve_sql_refs` matches it token by token against the whole candidate's lexemes inside the cited lines (string literals and comments stay opaque, also across lines), returns that exact span, and rejects another candidate, out-of-range or inverted ranges, lines without code, a `code` with no executable token, and code that only appears inside a literal or comment. Revision 16: strict line validation runs first; if only the line location fails (expression not in the cited lines, out-of-range/inverted range, lines without code), `code` is accepted only if it occurs exactly once in the same candidate as an exact contiguous lexeme sequence (never inside literals/comments); the real lines are computed from that match and `[SQL REFERENCE NORMALIZED]` logs declared/resolved lines and the reason (provenance only). `normalize=False` keeps the strict mode (used by `soporte_citas_sql.sql_refs`). A valid reference proves provenance, not semantic support. `code` is copied text again: a mis-copied expression is rejected (`docs/revisiones/ETIQUETAS_SALIDA/revision_8/`). `sql_fragment_matches` (exact lexemes) remains for comparing SQL text. Record: `docs/revisiones/ETIQUETAS_SALIDA/revision_7/`. Test fixtures translate quoted SQL into references with the non-suite helper `soporte_citas_sql.py`, which always binds to the received candidate and uses the production resolver to pick lines, so an invalid citation never becomes a valid reference.
  - Record: `docs/revisiones/CITAS_LITERALES/`.
- Design principles that recur throughout the code and its comments:
  - The user's literal text is the authority, and model paraphrases do not replace it.
  - The backend validates every LLM output against deterministic contracts.
  - When evidence is missing, the system declares the question unanswerable instead of inventing values.
  - Each kind of failure gets at most one correction attempt.
