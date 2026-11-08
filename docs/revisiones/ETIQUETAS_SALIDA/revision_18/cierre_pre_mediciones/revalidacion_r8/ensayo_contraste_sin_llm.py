"""Ensayo sin LLM del contraste de E6 con SQL real grabados (solo lectura). No sustituye a la revalidación: comprueba que las piezas del arnés funcionan contra la base.

Uso, desde prototype/: python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script>
"""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('revalidacion_r8', HERE / 'revalidacion_r8.py')
rv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rv)
frozen_reference = rv.e6_reference_by_label()
failures = 0
for run in ('E6_r1', 'E6_r2', 'E6_r3'):
    sql = (rv.INTEGRACION / 'latencia_e6' / 'medicion_r7' / 'salida' / run / 'sql_ejecutado.sql').read_text(encoding='utf-8')
    utc, lima = rv.run_through_executor(sql, 'UTC'), rv.run_through_executor(sql, 'America/Lima')
    contract = rv.e2_under_contract(sql)
    good = rv.by_label(utc) == frozen_reference and utc == lima and all(item['agrees'] for item in contract.values())
    failures += not good
    print(run, 'CUMPLE' if good else 'NO CUMPLE', 'ejecutor_utc_igual_referencia', rv.by_label(utc) == frozen_reference, 'ejecutor_lima_igual_utc', utc == lima,
          'contraejemplos_utc', sum(item['agrees'] for item in contract.values()), '/', len(contract))
print('referencia', json.dumps(frozen_reference, ensure_ascii=False))
print('RESULTADO:', 'CUMPLE' if not failures else 'NO CUMPLE')
sys.exit(1 if failures else 0)
