"""Comprobaciones deterministas de cada rechazo de 0d0961024c71 (sin LLM).

Uso, desde prototype/ (solo lee archivos del registro):
    ..\.venv\Scripts\python.exe -X utf8 -I <este script> [salida.json]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
sys.path.insert(0, str(Path(__file__).resolve().parent))
import backend.app.services.sql_semantic_validator_service as vm  # noqa: E402
from backend.app.services.documentary_reference_service import (  # noqa: E402
    DocumentRef, documentary_fragments, resolve_document_ref, uncovered_units,
)
from reconstruccion_0d0961024c71 import recorded  # noqa: E402

by, question, context = recorded()
fragments = documentary_fragments([], context)
report = {}
for index, (candidate, review) in enumerate(zip(by['SQL CANDIDATE'], by['SQL OPERATION REVIEW']), start=1):
    sql, review = candidate['json']['sql'], review['json']
    refs = []

    def check_sql(where, items):
        for item in items:
            _, error = vm.resolve_sql_refs([vm.SQLLineRef(**item)], sql)
            refs.append({'where': where, 'lines': [item['line_from'], item['line_to']], 'code': item['code'][:90],
                         'error': error})

    def check_doc(where, items):
        for item in items:
            refs.append({'where': where, 'doc': [item['fragment_id'], item['sentence_from'], item['sentence_to']],
                         'error': resolve_document_ref(DocumentRef(**item), fragments)[1]})
    for check in review['entity_grouping_checks']:
        check_sql('identity', check['identity_sql_lines'])
    for item in review['documentary_applicability_checks']:
        check_sql('applicability', item['sql_lines'])
        check_doc('applicability', item['document_refs'])
        for condition in item['conditions']:
            check_sql(f"condition/{condition['aspect']}", condition['sql_lines'])
            check_doc(f"condition/{condition['aspect']}", [condition['document_ref']])
        check_doc('non_condition', item['non_condition_refs'])
        for formula in item['formula_checks']:
            check_sql(f"formula/{formula['aspect']}/{formula['assessment']}", formula['sql_lines'])
            check_doc(f"formula/{formula['aspect']}", formula['document_refs'])
        scope = {DocumentRef(**c['document_ref']).fragment_hash for c in item['conditions']}
        missing = uncovered_units(scope, [DocumentRef(**c['document_ref']) for c in item['conditions']]
                                  + [DocumentRef(**r) for r in item['non_condition_refs']], fragments)
        texts = {fragment['fragment_id']: [fragment['text'][a:b] for a, b in fragment['units']] for fragment in fragments}
        uncovered = []
        for fragment_id, number, text in missing:
            # ¿Unidad partida por el solape? Contenida en una unidad de otro fragmento de la misma página.
            page = fragment_id.rsplit('_', 1)[0]
            containers = [(other, n) for other, items in texts.items() if other != fragment_id
                          and other.rsplit('_', 1)[0] == page
                          for n, unit in enumerate(items, 1) if text != unit and text in unit]
            uncovered.append({'fragment': fragment_id, 'unit': number, 'text': text,
                              'partial_overlap_of': containers})
    try:
        vm.assert_documentary_case_residuals(sql)
        barrier = None
    except ValueError as exc:
        barrier = str(exc)
    report[f'candidate_{index}'] = {
        'candidate_id': vm.sql_candidate(sql)['sql_candidate_id'],
        'invalid_refs': [item for item in refs if item['error']],
        'valid_ref_count': sum(1 for item in refs if not item['error']),
        'uncovered_units': uncovered,
        'barrier': barrier,
        'facts': vm._operation_facts(sql, None),
    }
text = json.dumps(report, ensure_ascii=False, indent=1, default=str)
if len(sys.argv) > 1:
    Path(sys.argv[1]).write_text(text, encoding='utf-8')
print(text)
