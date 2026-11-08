"""Mutantes del arnés, uno a uno, sobre una copia exportada de HEAD. Sin red, LLM ni base."""
import io
import subprocess
import tarfile
import tempfile
from pathlib import Path

REPO = Path('.').resolve()
PY = REPO.parent / '.venv/Scripts/python.exe'
BASE = 'docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/revalidacion_r8/'
TARGET = BASE + 'revalidacion_r8.py'
TEST = BASE + 'prueba_revalidacion_r8_offline.py'
MUTANTS = [
    ('el tope global no descuenta lo gastado', "GLOBAL_LIMITS['budget_usd'] - self.cost)", "GLOBAL_LIMITS['budget_usd'])"),
    ('los intentos globales no descuentan', "GLOBAL_LIMITS['max_attempts'] - self.attempts)", "GLOBAL_LIMITS['max_attempts'])"),
    ('la fase empieza sin margen', "if limits['budget_usd'] < MIN_PHASE_BUDGET or limits['max_attempts'] < 1:", 'if False:'),
    ('solo cuenta el primer intento', "cost = sum(record.get('cost_usd') or 0 for record in sent)", "cost = sum(record.get('cost_usd') or 0 for record in sent if record.get('retry_count') in (None, '0'))"),
    ('sin límite de peticiones', "if self.ledger.requests >= GLOBAL_LIMITS['max_requests']:", 'if False:'),
    ('la respuesta fijada no lleva el identificador', "'clarification_id': first['body']['clarification']['id']}", '}'),
    ('responde a una aclaración no pertinente', "        if not all(checks.values()):\n            return\n        before_reply", '        before_reply'),
    ('la pertinencia siempre pasa', "'aclaracion_pertinente': 'factura' in text and 'rechaz' in text and any('rechaz' in option.lower() for option in options),", "'aclaracion_pertinente': True,"),
    ('no comprueba el filtro', "'conserva_el_filtro': 'REJECTED' in (data.get('generated_sql') or ''),", "'conserva_el_filtro': True,"),
    ('Lima aislado decide el aprobado', "checks['contrato_utc_matriz_30_30'] = matrix.get('matrix', {}).get('UTC', {}).get('agree') == 30", "checks['contrato_utc_matriz_30_30'] = matrix.get('matrix', {}).get('America/Lima', {}).get('agree') == 30"),
    ('no compara Lima con UTC', "checks['ejecutor_lima_igual_utc'] = rows_utc is not None and rows_lima == rows_utc", "checks['ejecutor_lima_igual_utc'] = True"),
    ('no compara con la referencia', "checks['ejecutor_utc_igual_referencia'] = rows_utc is not None and by_label(rows_utc) == reference['E6_reference_by_label']", "checks['ejecutor_utc_igual_referencia'] = True"),
    ('ignora los contraejemplos', "checks['contrato_utc_contraejemplos_e2'] = bool(contract) and all(item['agrees'] for item in contract.values())", "checks['contrato_utc_contraejemplos_e2'] = True"),
    ('sin comprobación temporal específica', "if not (temporal_check or default_temporal_check)(out):", 'if False:'),
    ('no declara el límite de T1 y T2', "extra['limite'] = TEMPORAL_LIMIT", 'pass'),
    ('no exige el día comprobado', "'dia_comprobado': temporal.get('day_verified') is True,", "'dia_comprobado': True,"),
    ('no exige el aviso de columna', "notice = bool(undocumented) and 'Sin zona documentada' in answer and all(column in answer for column in undocumented)", 'notice = True'),
    ('no comprueba la congelación', "problems = frozen_problems(frozen, live) + list(", 'problems = list('),
    ('no exige perfil validated', "'perfil_modelos_validated': config.get('profile') == 'validated' and config.get('validated') is True,", "'perfil_modelos_validated': True,"),
    ('no exige la ausencia de Q4', "'sin_missing_not_excluded': not any('missing_not_excluded' in json.dumps(entry, ensure_ascii=False) for entry in exchange['entries']),", "'sin_missing_not_excluded': True,"),
    ('admite contradicción publicada', "(lines[-1].get('contradicciones') == 0 and 'error' not in lines[-1])", 'True'),
    ('no se detiene al primer fallo', "            stopped = stopped or f'{phase_spec[\"id\"]} no pasa'", '            pass'),
]


def run(folder):
    done = subprocess.run([str(PY), '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.', TEST], cwd=folder, capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=200)
    return done.returncode, ' '.join(l for l in (done.stdout + done.stderr).splitlines() if l.startswith(('OK', 'FAILED', 'Ran ')))


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
    folder = Path(temp) / 'copia'
    folder.mkdir()
    archive = subprocess.run(['git', 'archive', 'HEAD'], cwd=REPO, capture_output=True, check=True).stdout
    tarfile.open(fileobj=io.BytesIO(archive)).extractall(folder, filter='data')
    code, text = run(folder)
    print('BASE', code, text, flush=True)
    assert code == 0
    target = folder / TARGET
    original = target.read_bytes().decode('utf-8')
    survived = []
    for name, old, new in MUTANTS:
        source = original.replace('\r\n', '\n')
        assert source.count(old) == 1, (name, source.count(old))
        target.write_bytes(source.replace(old, new).encode('utf-8'))
        code, text = run(folder)
        print('DETECTADO' if code else 'SOBREVIVE', '|', name, '|', text[:60], flush=True)
        survived += [] if code else [name]
    print('sobreviven:', survived)
