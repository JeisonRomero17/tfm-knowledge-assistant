"""Mutantes uno a uno de los cambios del cierre, sobre una copia exportada de HEAD. Sin red ni LLM."""
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path('.').resolve()
PY = (REPO.parent / '.venv/Scripts/python.exe')
S = 'backend/app/services/'
CLASSES = ['CierreQ4PromptTests', 'ConfiguracionModelosTests', 'SesionUTCTests', 'ReferenciaTemporalTests']
MUTANTS = [
    ('Q4 restaurada', S + 'sql_semantic_validator_service.py', 'de una clave verificada) y registra', 'de una clave verificada, missing_not_excluded con null_propagation verificada) y registra'),
    ('arranque sin comprobar', 'backend/main.py', '    announce_configuration()\n', '    pass\n'),
    ('parcial sin perfil aceptada', 'backend/app/core/llm_config.py', 'elif declared is None and defined and not matches_validated:', 'elif False:'),
    ('default con variables aceptada', 'backend/app/core/llm_config.py', 'if declared == "default" and defined:', 'if False:'),
    ('validated sin comparar valores', 'backend/app/core/llm_config.py', 'matches_validated = not missing and not different', 'matches_validated = not missing'),
    ('esfuerzo sin modelo aceptado', 'backend/app/core/llm_config.py', 'if values[effort_name] and not values[model_name]:', 'if False:'),
    ('esfuerzo inválido aceptado', 'backend/app/core/llm_config.py', 'if effort and effort not in EFFORTS:', 'if False:'),
    ('el log no se publica', 'backend/app/core/llm_config.py', 'print("[LLM CONFIG]", json.dumps(configuration, ensure_ascii=False, sort_keys=True), flush=True)', 'pass'),
    ('sin fijar la zona', S + 'sql_executor.py', 'f"SET LOCAL TIME ZONE \'{SESSION_TIME_ZONE}\';"', '"SELECT 1;"'),
    ('instante siempre', S + 'sql_executor.py', 'if uses_current_time(sql):', 'if True:'),
    ('instante después de la consulta', S + 'sql_executor.py',
     '                cursor.execute(TRANSACTION_INSTANT_SQL)\n                transaction_instant = cursor.fetchone()[0]\n\n            cursor.execute(sql)\n',
     '                pass\n\n            cursor.execute(sql)\n            cursor.execute(TRANSACTION_INSTANT_SQL)\n            transaction_instant = cursor.fetchone()[0]\n'),
    ('extiende UTC a updated_at', 'backend/app/core/schema_registry.py', '    "support.cases.closed_at":', '    "support.cases.updated_at": {"time_zone": "UTC", "source": "x"},\n    "support.cases.closed_at":'),
    ('referencia enviada al modelo', S + 'synthesis_service.py', 'if key != "temporal_reference"', 'if key != "ninguna"'),
    ('sin aviso en criterios', S + 'execution_scope_service.py', 'scope_descriptions(step_results) + temporal_notes(step_results)', 'scope_descriptions(step_results)'),
    ('zona UTC listada como otra', S + 'sql_operation_facts_service.py', "- {'UTC'})", "- set())"),
    ('hecho del revisor sin actualizar', S + 'sql_operation_facts_service.py', "'session_time_zone_fixed_by_executor': True,", "'session_time_zone_fixed_by_executor': False,"),
]


def run(folder):
    args = [str(PY), '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.', 'verificar_cierre_pre_mediciones.py', *CLASSES]
    done = subprocess.run(args, cwd=folder, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=240)
    last = [l for l in (done.stdout + done.stderr).splitlines() if l.startswith(('OK', 'FAILED', 'Ran '))]
    return done.returncode, ' '.join(last[-2:])


with tempfile.TemporaryDirectory() as temp:
    folder = Path(temp) / 'copia'
    folder.mkdir()
    archive = subprocess.run(['git', 'archive', 'HEAD'], cwd=REPO, capture_output=True, check=True).stdout
    import io, tarfile
    tarfile.open(fileobj=io.BytesIO(archive)).extractall(folder, filter='data')
    code, text = run(folder)
    print('BASE', code, text, flush=True)
    assert code == 0
    survived = []
    for name, path, old, new in MUTANTS:
        target = folder / path
        raw = target.read_bytes().decode('utf-8')
        crlf = '\r\n' in raw
        s = raw.replace('\r\n', '\n')
        assert s.count(old) == 1, (name, s.count(old))
        target.write_bytes(((s.replace(old, new)).replace('\n', '\r\n') if crlf else s.replace(old, new)).encode('utf-8'))
        code, text = run(folder)
        print('DETECTADO' if code else 'SOBREVIVE', '|', name, '|', text[:70], flush=True)
        if not code:
            survived.append(name)
        target.write_bytes(raw.encode('utf-8'))
    print('sobreviven:', survived)
