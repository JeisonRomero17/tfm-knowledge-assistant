"""Reproducción local de la ejecución diagnóstica de D20 (estructura observada,
identificadores sintéticos)."""
import sys, io, json, contextlib
sys.path.insert(0, '.')
from verificar_diagnostico_declaraciones import *

BODY1 = 'Estas son 5 facturas de Atlas que no están rechazadas:\n' + '\n'.join(
    f"- {r['invoice_number']} \u2014 {r['status']}" for r in ROWS)
BODY2 = BODY1.split('\n', 1)[1]
pairs = [c for i, r in enumerate(ROWS) for c in (ev(r['invoice_number'], 'step_1_sql', 'invoice_number', i),
                                                  ev(r['status'], 'step_1_sql', 'status', i))]
first = gen(BODY1, ['step_1_sql'], OPERATION, claims=[ev('5', 'step_1_sql', 'result_summary.total_count')] + pairs)
second = gen(BODY2, ['step_1_sql'], OPERATION, claims=pairs)
print('intento 1:', signature(first))
print('intento 2:', signature(second))
service = synth(first, second)
out = io.StringIO()
with contextlib.redirect_stdout(out):
    try:
        r = service.synthesize(question=QUESTION_IDS, step_results=listing_steps())
        print('RESULTADO success; sufficient=', r.evidence_sufficient)
    except SynthesisEvidenceError as e:
        print('RESULTADO SynthesisEvidenceError')
log = out.getvalue()
print([l for l in log.splitlines() if l.startswith('RESULTADO')][0])
print('correcciones:', [c['outcome'] for c in corrections(log)], 'llamadas:', len(generation_calls(service)))
if len(generation_calls(service)) > 1:
    payload, _ = correction_payload(service)
    print('value_claim_issues:', payload['value_claim_issues'])
    print('granularity:', payload.get('value_claim_granularity'))
