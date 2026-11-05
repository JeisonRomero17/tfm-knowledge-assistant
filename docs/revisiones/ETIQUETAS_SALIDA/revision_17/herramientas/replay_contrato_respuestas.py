"""Replay offline (sin proveedor) de las respuestas reales guardadas por la decisión de producción.

Para cada ejecución guardada (e5, e6, M1 y brazo B): reconstruye el formato con el código actual, valida
el objeto parseado guardado contra ese formato (punto fijo: validar y volcar devuelve lo mismo) y vuelve a
decidir con el backend; compara con el veredicto y el error registrados.

Uso, desde prototype/:
    ..\.venv\Scripts\python.exe -X utf8 -I <este script>
"""
import contextlib, importlib.util, io, json, os, sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, '.')
os.environ['OPENAI_BASE_URL'] = 'http://127.0.0.1:9/v1'
from openai.resources.responses import Responses  # noqa: E402
import backend.app.services.sql_service as sm  # noqa: E402
import backend.app.services.sql_semantic_validator_service as vm  # noqa: E402

P = Path('docs/revisiones/ETIQUETAS_SALIDA')
spec = importlib.util.spec_from_file_location('piloto', P / 'revision_16/piloto/piloto.py')
piloto = importlib.util.module_from_spec(spec); spec.loader.exec_module(piloto)
by, step_query, context = piloto._replay_module().recorded()


def replay(name, outputs):
    queue = list(outputs)
    checks = []

    def parse(self, *args, **kwargs):
        fmt, recorded = queue.pop(0)
        assert fmt == kwargs['text_format'].__name__, (fmt, kwargs['text_format'].__name__)
        parsed = kwargs['text_format'].model_validate(recorded)
        checks.append(parsed.model_dump(mode='json') == recorded)
        return SimpleNamespace(output_parsed=parsed, model='replay', usage=None)

    sql = (piloto.SQL_DIR / f'{name}.sql').read_text(encoding='utf-8').rstrip('\n')
    original = Responses.parse
    Responses.parse = parse
    try:
        with patch.object(sm, 'execute_read_only_sql', return_value={'rows': [], 'columns': []}), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                sm.SQLService()._execute_checked(generation=piloto._replay_module().generation(sql, by),
                                                 question=step_query, domain='cobalto', dependency_context=context)
                accepted, error = True, None
            except Exception as exc:  # noqa: BLE001
                accepted, error = False, f'{type(exc).__name__}: {exc}'
    finally:
        Responses.parse = original
    return accepted, error, checks, len(queue)


results = []
for run_dir, label in ((P / 'revision_16/piloto/ejecucion_5', 'e5'), (P / 'revision_16/piloto/ejecucion_6', 'e6')):
    calls = [json.loads(l) for l in (run_dir / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
    position = 0
    for name in piloto.ORDER:
        path = run_dir / f'fase1_{name}.json'
        if not path.exists():
            continue
        recorded = json.loads(path.read_text(encoding='utf-8'))
        mine = calls[position:position + recorded['calls']]; position += recorded['calls']
        accepted, error, checks, left = replay(name, [(c['format'], c['output_parsed']) for c in mine])
        results.append((label, name, 1, accepted == (recorded['error'] is None), error == recorded['error'], checks, left))
m1 = P / 'revision_17/comparacion_m1/ejecucion_1'
m1_calls = [json.loads(l) for l in (m1 / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
for path in sorted(m1.glob('rep*_*.json')):
    run = json.loads(path.read_text(encoding='utf-8'))
    mine = [(c['format'], c['output_parsed']) for c in m1_calls if c['repetition'] == run['repetition'] and c['sql'] == run['sql']]
    accepted, error, checks, left = replay(run['sql'], mine)
    results.append(('M1', run['sql'], run['repetition'], accepted == run['accepted'], error == run['error'], checks, left))
for r in results:
    print(*r)
print('todas iguales:', all(r[3] and r[4] and all(r[5]) and r[6] == 0 for r in results), len(results))

# Brazo B: formato cerrado y decide()
spec = importlib.util.spec_from_file_location('cr', P / 'revision_17/brazo_b/comprobar_reglas.py')
cr = importlib.util.module_from_spec(spec); spec.loader.exec_module(cr)
ids = [r['id'] for r in cr.evaluador.load_rules()['reglas']]
fmt = cr.review_format(ids)
b = P / 'revision_17/brazo_b/ejecucion_1'
for path in sorted(b.glob('rep1_*.json')):
    run = json.loads(path.read_text(encoding='utf-8'))
    out = run['call']['output_parsed']
    fixed = fmt.model_validate(out).model_dump(mode='json') == out
    same = cr.decide(out, cr._sql(run['sql']), ids) == run['outcome']
    print('B', run['sql'], 'punto fijo', fixed, 'decide igual', same, 'veredicto', run['outcome']['verdict'])

# Recuento de campos del revisor: errors no vacío, valid frente a veredicto, checks duplicados
ops = []
for run_dir, label in ((P / 'revision_16/piloto/ejecucion_5', 'e5'), (P / 'revision_16/piloto/ejecucion_6', 'e6'), (m1, 'M1')):
    for l in (run_dir / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines():
        c = json.loads(l)
        if c['format'].startswith('Authorized'):
            o = c['output_parsed']
            ops.append((label, c.get('repetition', 1), c.get('sql', '?'), o['valid'], len(o['errors']), len(o['issues']),
                        len(o['documentary_rule_checks'])))
for o in ops:
    print('OP', *o)
