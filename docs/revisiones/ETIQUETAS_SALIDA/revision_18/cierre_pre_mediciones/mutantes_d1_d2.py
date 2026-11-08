"""Mutantes de D1 y D2, uno a uno, sobre una copia exportada de HEAD. Sin red, LLM ni base."""
import io
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REPO = Path('.').resolve()
PY = REPO.parent / '.venv/Scripts/python.exe'
S = 'backend/app/services/structured_sql_service.py'
O = 'backend/app/services/orchestrator_service.py'
A = 'backend/app/services/analysis_state_service.py'
CLASSES = ['LiteralesTemporalesTests', 'SecuenciaPeriodoPerdidoTests', 'EstadoActualHoyTests', 'CorreccionPeriodoPropioTests', 'LecturaPeriodoCierreTests', 'PeriodoViaTipadaTests', 'RepeticionSecuenciasGrabadasTests', 'RecorridoDesdeEstadoTests', 'P8FrenteAmbiguoTests', 'P8EstadoCoherenteTests', 'SalidaAclaracionTests']
MUTANTS = [
    ('literal sin validar', S, "                validate_temporal_literals(key, name, columns[name].get('type'), values)\n", ''),
    ('sin validar el calendario', S, "                datetime.fromisoformat(text.replace('Z', '+00:00'))\n", '                pass\n'),
    ('timestamp admite zona', S, "'timestamp' if 'timestamp' in kind else None)", "'timestamptz' if 'timestamp' in kind else None)"),
    ('date admite hora', S, "family = ('date' if kind == 'date' else", "family = ('timestamp' if kind == 'date' else"),
    ('solo el primer valor', S, '    for value in values:\n        text = str(value).strip()', '    for value in values[:1]:\n        text = str(value).strip()'),
    ('guarda desactivada', O, '                if lost_periods:\n', '                if False:\n'),
    ('aclaración se vuelve fallo', O, '                    raise ScopeClarificationRequired(\n                        f"¿Quieres el estado', '                    raise ValueError(\n                        f"¿Quieres el estado'),
    ('population cuenta como periodo', S, "if key != 'population' and isinstance(criterion, dict) and criterion.get('origin') == 'user':", "if isinstance(criterion, dict) and criterion.get('origin') == 'user':"),
    ('criterio documental cuenta', S, "if key != 'population' and isinstance(criterion, dict) and criterion.get('origin') == 'user':", "if key != 'population' and isinstance(criterion, dict):"),
    ('estado exige periodo', S, "    if temporal_reading(question) in (None, 'state'):\n        return []\n", "    if temporal_reading(question) is None:\n        return []\n"),
    ('estado ofrece el tipo', S, "    if question is not None and temporal_reading(question) in (None, 'state'):\n        return None\n", "    if question is not None and temporal_reading(question) is None:\n        return None\n"),
    ('cierre: retirada se acredita', S, "    if question is not None and temporal_reading(question) in (None, 'state'):\n        return None\n", "    if question is not None and temporal_reading(question) == 'state':\n        return None\n"),
    ('hecho leído como estado', S, "    if EVENT_WORDS.search(question):\n        return 'event'\n", ''),
    ('ayer leído como estado', S, "    if len(mentions) > 1 or mentions[0][0] != 'current_day':\n", "    if len(mentions) > 1:\n"),
    ('clave acreditada sin tipo', S, "            if required and not any(c.get('value_source') == required['value_source'] for c in binding['conditions']):\n", '            if False:\n'),
    ('corrección sin nombrar el periodo', A, '                            + temporal_period_hint(question)\n', ''),
    ('cierre: la cita basta sin statement', S, "            held |= cited & {item[0] for item in _period_mentions(criterion.get('statement'))}\n", '            held |= cited\n'),
    ('cierre: ambiguo con clave no se aclara', O, '                if to_clarify:\n', '                if False:\n'),
    ('cierre: periodo guardado no evita aclarar', S, 'if source not in stored]', 'if True]'),
    ('cierre: retirada exige el periodo', S, "    return [item for item in _period_mentions(question) if not WITHDRAWN_PERIOD.search((question or '')[:item[2]])]\n", '    return _period_mentions(question)\n'),
    ('cierre: participio de estado leído como hecho', S, "    if phrase and not EVENT_WORDS.search(question[:phrase.start()] + ' ' + question[phrase.end():]):\n        return 'state'\n", ''),
    ('D10: evento fuera de la frase ignorado', S, "    if phrase and not EVENT_WORDS.search(question[:phrase.start()] + ' ' + question[phrase.end():]):\n", '    if phrase:\n'),
    ('D10: resolve no detecta', A, '                if temporal_reading(question) == "state":\n', '                if False:\n'),
    ('D10: la statement no cuenta', S, '        if stated or _only_expresses_a_period(criterion.get(\'evidence_quote\') or \'\'):\n', "        if _only_expresses_a_period(criterion.get('evidence_quote') or ''):\n"),
    ('D10: la cita sola no cuenta', S, '        if stated or _only_expresses_a_period(criterion.get(\'evidence_quote\') or \'\'):\n', '        if stated:\n'),
    ('D10: criterio heredado revisado', S, "        if isinstance(inherited.get(key), dict) and inherited[key].get('statement') == criterion.get('statement'):\n            continue\n", ''),
    ('D10: filtro legítimo rechazado', S, "    return not (set(re.findall(r'\\w+', remaining.casefold())) - PERIOD_CONNECTORS)\n", '    return True\n'),
    ('D10: palabras vacías cuentan como contenido', S, "    return not (set(re.findall(r'\\w+', remaining.casefold())) - PERIOD_CONNECTORS)\n", "    return not set(re.findall(r'\\w+', remaining.casefold()))\n"),
    ('D10: mensaje sin claves', S, "Las keys {listed} no pueden expresarlo", 'Las keys no pueden expresarlo'),
    ('salida: pregunta publicada como éxito', O, '        if clarification_question:\n', '        if False:\n'),
    ('salida: evidencia citada no impide', 'backend/app/services/synthesis_service.py', 'if not body or generation.used_evidence_ids or any(item.resolved for item in generation.operations):', 'if not body or any(item.resolved for item in generation.operations):'),
    ('salida: operación resuelta no impide', 'backend/app/services/synthesis_service.py', 'if not body or generation.used_evidence_ids or any(item.resolved for item in generation.operations):', 'if not body or generation.used_evidence_ids:'),
    ('salida: frase declarativa aclara', 'backend/app/services/synthesis_service.py', "return body if stops and body[min(stops)] == '?' else None", "return body if stops and '?' in body else None"),
    ('salida: fallos también aclaran', O, '                if not partial_errors and not partial_synthesis else None\n', '                if True else None\n'),
    ('cierre: gerundio leído como estado', S, r"\s+(?!\w+ndo(?!\w))\w+\s+hoy", r"\s+\w+\s+hoy"),
    ('cierre: repite condiciones idénticas', S, 'for p in dict.fromkeys(all_predicates))', 'for p in all_predicates)'),
    ('cierre: SQL libre con periodo acreditado', 'backend/app/services/sql_service.py', '            if (structured is None and payload.get("accredited_temporal_bounds")\n', '            if (False and payload.get("accredited_temporal_bounds")\n'),
    ('cierre: SQL completo exigido también se bloquea', 'backend/app/services/sql_service.py', '                    and getattr(generation, "_generation_mode", None) != "sql"):\n', '                    ):\n'),
    ('D3: resolve no detecta', A, '                if temporal_reading(question) == "event":\n', '                if False:\n'),
    ('D3: resolve corrige lo ambiguo', A, '                if temporal_reading(question) == "event":\n', '                if temporal_reading(question) in ("event", "ambiguous"):\n'),
    ('D3: pista en lectura ambigua', S, "    if temporal_reading(question) != 'event':\n        return ''\n", "    if temporal_reading(question) in (None, 'state'):\n        return ''\n"),
    ('D3: revisa antes de rechazar', A, '                            raise ValueError(lost_period_message(lost_periods))\n', '                            review_analysis_state(self.client, self.model, question, {}, candidate, sql_capabilities, catalog, None, None); raise ValueError(lost_period_message(lost_periods))\n'),
]


def run(folder):
    args = [str(PY), '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.', 'verificar_periodos_robustez.py', *CLASSES]
    done = subprocess.run(args, cwd=folder, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=240)
    return done.returncode, ' '.join(l for l in (done.stdout + done.stderr).splitlines() if l.startswith(('OK', 'FAILED', 'Ran ')))


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
    folder = Path(temp) / 'copia'
    folder.mkdir()
    tarfile.open(fileobj=io.BytesIO(subprocess.run(['git', 'archive', 'HEAD'], cwd=REPO, capture_output=True, check=True).stdout)).extractall(folder, filter='data')
    code, text = run(folder)
    print('BASE', code, text, flush=True)
    assert code == 0
    survived = []
    for name, path, old, new in [m for m in MUTANTS if not sys.argv[1:] or m[0] in sys.argv[1:]]:
        target = folder / path
        raw = target.read_bytes().decode('utf-8')
        crlf = '\r\n' in raw
        source = raw.replace('\r\n', '\n')
        assert source.count(old) == 1, (name, source.count(old))
        changed = source.replace(old, new)
        target.write_bytes((changed.replace('\n', '\r\n') if crlf else changed).encode('utf-8'))
        code, text = run(folder)
        print('DETECTADO' if code else 'SOBREVIVE', '|', name, '|', text[:60], flush=True)
        survived += [] if code else [name]
        target.write_bytes(raw.encode('utf-8'))
    print('sobreviven:', survived)
