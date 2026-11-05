"""Contraste de solo lectura: candidato 2 rechazado (16d17b837188) frente a la
referencia independiente, en la base activa.

No valida el sistema (el sistema no ejecutó este SQL). Solo mide si el
rechazo descartó un resultado correcto. Usa execute_read_only_sql (SET
TRANSACTION READ ONLY, timeout y rollback) y la herramienta de referencia de
la revisión 8, que se ejecuta justo después.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -I -X utf8 docs\\revisiones\\ETIQUETAS_SALIDA\\revision_10\\herramientas\\contraste_candidato_lectura.py <salida.json>
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from backend.app.services.sql_executor import execute_read_only_sql

record = json.loads(Path(__file__).with_name('registro_16d17b837188.json').read_text(encoding='utf-8'))
sql = record['candidate_2'].replace('SELECT\n  CASE', 'SELECT\n  oc.assigned_agent_id AS agent_key,\n  CASE', 1)
result = execute_read_only_sql(sql=sql, domain='cobalto')
candidate = {str(row['agent_key']): row['overdue_cases'] for row in result['rows']}

reference_path = Path(sys.argv[1]).with_name('referencia_lectura.json')
subprocess.run([sys.executable, '-I', '-X', 'utf8',
                'docs/revisiones/ETIQUETAS_SALIDA/revision_8/herramientas/referencia_sla_lectura.py',
                str(reference_path), '120'], check=True, capture_output=True)
reference = json.loads(reference_path.read_text(encoding='utf-8'))
expected = {str(item['assigned_agent_id']): item['count'] for item in reference['breached_by_agent']}

report = {
    'note': 'Contraste local de solo lectura; el sistema no ejecutó este SQL.',
    'candidate_rows': [{k: v for k, v in row.items()} for row in result['rows']],
    'candidate_by_key': candidate,
    'reference_by_key': expected,
    'reference_t_ref': reference['t_ref'],
    'open_cases_near_threshold': reference['open_cases_near_threshold'],
    'equal': candidate == expected,
}
Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
print(json.dumps(report, ensure_ascii=False, indent=1, default=str))
