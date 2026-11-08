"""Aplica el prototipo a las generaciones reales grabadas, con sus value_claims y su evidencia. Sin red ni LLM.

Busca cada SynthesisGeneration grabada y la empareja con los pasos de la ejecución cuya respuesta final contiene su cuerpo.
Escribe simulacion.json con los recuentos y cada valor no vinculado. Controles: permuta dos valores vinculados distintos.
"""
import collections
import contextlib
import glob
import importlib.util
import io
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, '.')
from backend.app.models.synthesis_models import SynthesisGeneration
from backend.app.services.synthesis_service import SynthesisService as S

HERE = Path(__file__).parent
_spec = importlib.util.spec_from_file_location('prototipo_vinculo', HERE / 'prototipo_vinculo.py')
pv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pv)
ROOT = 'docs/revisiones/ETIQUETAS_SALIDA/revision_18'


def walk(node):
    if isinstance(node, dict):
        if isinstance(node.get('value_claims'), list) and isinstance(node.get('answer'), str):
            yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)
    elif isinstance(node, str) and node.startswith('{') and 'value_claims' in node:
        with contextlib.suppress(ValueError):
            yield from walk(json.loads(node))


def files():
    return [f for f in glob.glob(ROOT + '/**/*', recursive=True) if 'copia_de_entrega' not in f and f.endswith(('.json', '.jsonl'))]


def records(path):
    text = open(path, encoding='utf-8').read()
    if path.endswith('.jsonl'):
        for line in text.splitlines():
            with contextlib.suppress(ValueError):
                yield json.loads(line)
    else:
        with contextlib.suppress(ValueError):
            yield json.loads(text)


def run_results(node):
    if isinstance(node, dict):
        if isinstance(node.get('answer'), str) and isinstance(node.get('steps'), dict):
            yield node
        for value in node.values():
            yield from run_results(value)
    elif isinstance(node, list):
        for value in node:
            yield from run_results(value)


generations, runs = {}, []
for path in files():
    for record in records(path):
        if isinstance(record, dict) and 'entradas' in path:
            continue
        for item in walk(record):
            generations[(item['answer'], json.dumps(item['value_claims'], sort_keys=True))] = item
        for result in run_results(record):
            runs.append(result)

seen, stats, unbound, flagged = set(), collections.Counter(), [], []
controls = detected = total = multi = 0
claims_total = claims_with_row = 0
for (body, _), item in generations.items():
    match = next((r for r in runs if body and body in r['answer']), None)
    if match is None:
        stats['generacion_sin_ejecucion'] += 1
        continue
    key = (body, json.dumps(match['steps'], sort_keys=True, default=str)[:3000])
    if key in seen:
        continue
    seen.add(key)
    total += 1
    generation = SynthesisGeneration.model_validate({**item, 'operations': item.get('operations') or []})
    with contextlib.redirect_stdout(io.StringIO()):
        _, index = S.__new__(S)._build_evidence(match['steps'])
    for claim in generation.value_claims:
        if claim.source == 'evidence_value' and claim.reference:
            claims_total += 1
            claims_with_row += claim.reference.row is not None
    cited = set(generation.used_evidence_ids)
    if not pv.tables(index, cited):
        continue
    multi += 1
    for step_id in pv.tables(index, cited):
        stats['tabla_' + str(match['steps'][step_id].get('tool'))] += 1
    findings = pv.analyze(body, generation, index)
    for finding in findings:
        stats[finding['clase']] += 1
        if finding['clase'] in ('otra_fuente', 'sin_entidad', 'varias_entidades', 'no_interpretable_comparacion'):
            unbound.append(finding)
        if finding['clase'] in pv.BLOCKING:
            flagged.append(finding)
    # Control: permutar dos valores distintos de unidades ya vinculadas.
    bound = [f for f in findings if f['clase'] == 'vinculado' and re.fullmatch(r'\d+', f['valor'] or '')]
    pair = next(((a, b) for i, a in enumerate(bound) for b in bound[i + 1:] if a['valor'] != b['valor'] and a['unidad'] != b['unidad'] and a['campo'] == b['campo']), None)
    if pair:
        a, b = pair
        swap = lambda text, old, new: re.sub(r'(?<![\w.,-])' + re.escape(old) + r'(?![\w-])', new, text, count=1)
        plain = body.replace('**', '')
        mutated = plain.replace(a['unidad'], swap(a['unidad'], a['valor'], b['valor']), 1).replace(b['unidad'], swap(b['unidad'], b['valor'], a['valor']), 1)
        controls += 1
        detected += bool(pv.blocking(pv.analyze(mutated, generation, index)))

result = {'generaciones_reales_distintas': total, 'con_2_o_mas_filas': multi, 'clases': dict(stats),
          'declaraciones_evidence_value': claims_total, 'con_fila_declarada': claims_with_row,
          'bloqueos_en_respuestas_reales': flagged, 'controles_permutados': controls, 'controles_detectados': detected,
          'no_vinculados': unbound}
(HERE / 'simulacion.json').write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
print(json.dumps({k: v for k, v in result.items() if k not in ('no_vinculados',)}, ensure_ascii=False, indent=1)[:1800])
for item in unbound:
    print(item['clase'], '|', item['valor'], '|', item['unidad'][:150])
