"""Segunda tanda (código revisado tras la revisión de las excepciones). Mutantes de las correcciones de los fallos de la batería, uno a uno, sobre una copia exportada de HEAD. Sin red, LLM ni base.

Uso, desde prototype/: ..\\.venv\\Scripts\\python.exe -X utf8 <este script> [nombre del mutante ...]
"""
import io
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REPO = Path('.').resolve()
PY = REPO.parent / '.venv/Scripts/python.exe'
O = 'backend/app/services/orchestrator_service.py'
A = 'backend/app/services/analysis_state_service.py'
S = 'backend/app/services/structured_sql_service.py'
T = 'backend/app/services/text_to_sql_service.py'
Q = 'backend/app/services/sql_service.py'
V = 'backend/app/services/sql_semantic_validator_service.py'
P = 'backend/app/services/planner_service.py'
CLASSES = ['BateriaP8CorreccionD10Tests', 'BateriaP3bDependenciaTests', 'BateriaP6AgrupacionTests', 'BateriaP7CampoNoPedidoTests',
           'BateriaP7OrdenAcreditadoTests', 'BateriaP7RevisorTests', 'BateriaConservacionTests']
MUTANTS = [
    # P3b: el rechazo se mantiene y los pasos previos no comparten nombre con los del plan
    ('autodependencia aceptada', O, '            if any(dependency not in seen for dependency in step.depends_on):',
     '            if any(dependency not in seen and dependency != step.step_id for dependency in step.depends_on):'),
    ('contexto con step_id de turnos previos', P, '    mark_previous_turn_steps(context)\n', ''),
    ('solo se renombran las ejecuciones', P, 'if key in ("executions", "result_populations") and isinstance(item, list):',
     'if key in ("executions",) and isinstance(item, list):'),
    ('el contrato no nombra previous_turn_step', P, '  pasos de turnos anteriores aparecen en conversation_context como\n  previous_turn_step y',
     '  pasos de turnos anteriores aparecen en conversation_context como\n  step_id y'),
    # P8
    ('mensaje sin keys nuevas', S, "    new = [key for key in keys if key not in set(inherited or ())]\n", '    new = []\n'),
    ('todas las keys como heredadas', A, 'question, conflicts, [key for key in conflicts if key in inherited]))', 'question, conflicts, conflicts))'),
    ('el remove de la key nueva no se omite', A, '            if attempt == 1 and omitted_new_keys:\n', '            if False:\n'),
    ('se omite cualquier remove', A, '            if operation.action == "remove" and pair in keys and pair not in stored:\n',
     '            if operation.action == "remove":\n'),
    ('se omiten keys guardadas', A, '            if operation.action == "remove" and pair in keys and pair not in stored:\n',
     '            if operation.action == "remove" and pair in keys:\n'),
    ('omisión en cualquier ámbito', A, '            pair = (scope.scope_id, operation.key)\n', '            pair = (next(iter(keys))[0], operation.key)\n'),
    ('instrucción genérica de citas', A, '                if getattr(exc, "temporal_state_new_keys", None) is not None:\n', '                if False:\n'),
    # P6
    ('sin agrupación degenerada', Q, '                if not (degenerate_columns and degenerate_grouping(', '                if not (False and degenerate_grouping('),
    ('acepta cualquier estructura', Q, """                if not (degenerate_columns and degenerate_grouping(repaired_query, degenerate_columns, scope)
                        and structured_repair_keeps_criteria(repaired_query, scope)):""", """                if not degenerate_columns:"""),
    ('vuelta estructurada sin conservar filtros', Q, '                        and structured_repair_keeps_criteria(repaired_query, scope)):', '                        ):'),
    ('criterio sin condiciones aceptado', T, '        if binding is None or (key != "population" and not binding.get("conditions")):', '        if binding is None:'),
    ('binding ausente aceptado', T, '        if binding is None or (key != "population" and not binding.get("conditions")):',
     '        if binding is not None and key != "population" and not binding.get("conditions"):'),
    ('la reparación sigue en SQL completo', Q, 'generation_mode=(None if degenerate_columns else getattr(generation, "_generation_mode", None)),',
     'generation_mode=getattr(generation, "_generation_mode", None),'),
    ('in con varios valores fija la columna', T, '                    and len(condition.get("values") or []) == 1):', '                    ):'),
    ('un criterio documental fija la columna', T, ' or criterion.get("origin") != "user"\n', '\n'),
    ('agrupación única aunque haya otros motivos', T, '    if full_sql_reasons(output_plan, scope, dimensions, _simple_count_metric(output_plan)) != ["grouping"]:',
     '    if not dimensions:'),
    ('la generación no marca la agrupación', T, '                if payload.get("generation_mode") == "sql" and payload.get("analysis_scope") else []))',
     '                if False else []))'),
    # P7: campos
    ('retira aunque ninguno tenga texto propio', T, '    if any(flags) and not all(flags):\n', '    if any(flags):\n'),
    ('no retira el campo de selección', T, '        plan = plan.model_copy(update={"fields": [field for field, flag in zip(plan.fields, flags) if not flag]})\n', '        pass\n'),
    ('el plan de salida no filtra', T, '    plan = without_selection_only_fields(plan, payload.get("analysis_scope"), payload["current_question"])\n', ''),
    ('request_kind ignorado', T, '    if requested and defaults:\n', '    if False:\n'),
    ('se retiran campos pedidos', T, '    if requested and defaults:\n', '    if defaults:\n'),
    ('la generación recibe request_kind', T, '    return plan.model_dump(mode="json", exclude={"fields": {"__all__": {"request_kind"}}})', '    return plan.model_dump(mode="json")'),
    # P7: orden acreditado
    ('el revisor no recibe el orden', V, '        "accredited_ordering": accredited_ordering(ordering_decision),\n', ''),
    ('objeción no detectada', V, '    return (decision.get("effective") in ("explicit", "implicit_selection") and decision.get("basis") == "user_literal"',
     '    return False and (decision.get("effective") in ("explicit", "implicit_selection") and decision.get("basis") == "user_literal"'),
    ('orden sin base literal', V, ' and decision.get("basis") == "user_literal"\n', '\n'),
    ('cualquier objeción de orden', V, '                    and issue.get("ordering_claim") in ("unrequested_order", "selection_order") for issue in issues or []))',
     '                    for issue in issues or []))'),
    ('la reparación no recibe el aviso', Q, '            if (generation is not None and generation.structured_query is not None\n                    and generation.structured_query.order_by',
     '            if (False and generation is not None and generation.structured_query is not None\n                    and generation.structured_query.order_by'),
    # Revisor
    ('contradicción ignorada', V, '        if found and "defect" not in found:\n', '        if False:\n'),
    ('contradicción como defecto del SQL', V, '                f"Revisión contradictoria: el aspecto {issue.aspect}', '                f"Contradicción: el aspecto {issue.aspect}'),
    ('comprobación defect sin issue no bloquea', V, '        if "defect" in found and aspect not in issue_aspects:\n', '        if False:\n'),
    ('errors vuelve al esquema', V, '"issues", "valid"], ["errors"]))', '"issues", "valid"], []))'),
    ('comprobaciones al final', V, '["aspect_checks", "grouping_kind", "entity_grouping_checks", "issues", "valid"]',
     '["grouping_kind", "entity_grouping_checks", "issues", "valid", "aspect_checks"]'),
]


REF = __import__('os').environ.get('MUTANTES_REF', 'HEAD')
MIN_FREE_GB = 1.2


def free_gb():
    """Memoria física libre (Windows), para no lanzar un mutante sin margen."""
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong), ('ullTotalPhys', ctypes.c_ulonglong),
                    ('ullAvailPhys', ctypes.c_ulonglong), ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                    ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong), ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
    status = Status()
    status.dwLength = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.ullAvailPhys / 2 ** 30


def run(folder):
    args = [str(PY), '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.', 'verificar_bateria_fallos.py', *CLASSES]
    done = subprocess.run(args, cwd=folder, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
    return done.returncode, ' '.join(line for line in (done.stdout + done.stderr).splitlines() if line.startswith(('OK', 'FAILED', 'Ran ')))


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
    folder = Path(temp) / 'copia'
    folder.mkdir()
    tarfile.open(fileobj=io.BytesIO(subprocess.run(['git', 'archive', REF], cwd=REPO, capture_output=True, check=True).stdout)).extractall(folder, filter='data')
    print('REF', subprocess.run(['git', 'rev-parse', '--short', REF], cwd=REPO, capture_output=True, text=True).stdout.strip(), flush=True)
    code, text = run(folder)
    print('BASE', code, text, flush=True)
    assert code == 0
    sources = {}
    for name, path, old, new in MUTANTS:
        raw = (folder / path).read_bytes().decode('utf-8')
        assert raw.replace('\r\n', '\n').count(old) == 1, (name, raw.replace('\r\n', '\n').count(old))
    survived = []
    for name, path, old, new in [m for m in MUTANTS if not sys.argv[1:] or m[0] in sys.argv[1:]]:
        if free_gb() < MIN_FREE_GB:
            print(f'[PAUSA MEMORIA] {free_gb():.2f} GB libres antes de «{name}»: se detiene sin ejecutarlo.', flush=True)
            break
        target = folder / path
        raw = target.read_bytes().decode('utf-8')
        crlf = '\r\n' in raw
        changed = raw.replace('\r\n', '\n').replace(old, new)
        target.write_bytes((changed.replace('\n', '\r\n') if crlf else changed).encode('utf-8'))
        code, text = run(folder)
        print('DETECTADO' if code else 'SOBREVIVE', '|', name, '|', text[:60], flush=True)
        survived += [] if code else [name]
        target.write_bytes(raw.encode('utf-8'))
    print('sobreviven:', survived)
