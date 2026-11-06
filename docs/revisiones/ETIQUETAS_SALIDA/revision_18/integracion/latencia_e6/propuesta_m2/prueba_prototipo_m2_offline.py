"""Pruebas SIN red, LLM ni base del prototipo de M2, con el `decide` de producción sin modificar y las respuestas reales grabadas.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
import copy
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import prototipo_m2 as pm  # noqa: E402
import backend.app.services.documentary_rule_check_service as dcs  # noqa: E402

DATA = json.loads((HERE / 'casos_decide.json').read_text(encoding='utf-8'))
CASES = DATA['casos']


def items_of(case):
    return dcs._rule_items(DATA['reglas'][','.join(case['paginas'])])


def by_group(name, accepted=True):
    for case in CASES:
        if case['grupo'] == name and bool(case['decide'][0] or case['decide'][1]) != accepted:
            return case
    raise AssertionError(name)


def decide_compact(case, compact):
    items, assertions = items_of(case)
    expanded, info = pm.expandir(compact)
    return dcs.decide(expanded, items, assertions, case['sql'], {'sla_rule'}, ()), info


class PrototipoM2Tests(unittest.TestCase):

    def test_decide_is_identical_on_every_recorded_reply(self):
        self.assertGreaterEqual(len(CASES), 29)
        for variant in ('B', 'C'):
            for index, case in enumerate(CASES):
                with self.subTest(f'{case["grupo"]}#{index}/{variant}'):
                    result, info = decide_compact(case, pm.compactar(case['review'], case['sql_candidate_id'], variant))
                    self.assertEqual(list(result), case['decide'])
                    self.assertEqual(info['defectos'], [])

    def test_recorded_rejections_keep_their_exact_reasons(self):
        control = next(c for c in CASES if c['grupo'] == 'CTRL_fechas')
        result, _ = decide_compact(control, pm.compactar(control['review'], control['sql_candidate_id']))
        self.assertTrue(any('fecha de cierre es posterior al instante de referencia' in e for e in result[0]))
        inconclusive = next(c for c in CASES if c['grupo'] == 'H1' and c['decide'][1])
        result, _ = decide_compact(inconclusive, pm.compactar(inconclusive['review'], inconclusive['sql_candidate_id']))
        self.assertEqual(len(result[1]), 7)
        self.assertEqual(result[1], inconclusive['decide'][1])  # motivos de incertidumbre, palabra por palabra

    def compact_case(self):
        case = next(c for c in CASES if c['grupo'] == 'E6_r7' and not c['decide'][0] and not c['decide'][1])
        return case, pm.compactar(case['review'], case['sql_candidate_id'])

    def implemented_rule(self, compact):
        return next(k for k, v in compact['rules'].items() if v['status'] == 'implemented')

    def test_missing_rule_decision_blocks(self):
        case, compact = self.compact_case()
        del compact['rules'][self.implemented_rule(compact)]
        (sql_errors, review_errors), _ = decide_compact(case, compact)
        self.assertTrue(any('sin decisión' in e for e in review_errors))

    def test_unknown_or_duplicated_evidence_id_blocks_that_decision(self):
        case, compact = self.compact_case()
        rule = self.implemented_rule(compact)
        compact['rules'][rule]['evidence_ids'] = ['E999']
        (_, review_errors), info = decide_compact(case, compact)
        self.assertTrue(any('sin evidencia verificable' in e for e in review_errors))
        self.assertEqual(info['defectos'], [{'decision': rule, 'evidence_ids_invalidos': ['E999']}])
        case, compact = self.compact_case()
        first = compact['evidence'][0]
        compact['evidence'].append(copy.deepcopy(first))
        (_, review_errors), info = decide_compact(case, compact)
        self.assertTrue(review_errors)
        self.assertTrue(info['defectos'])

    def test_implemented_without_evidence_blocks(self):
        case, compact = self.compact_case()
        compact['rules'][self.implemented_rule(compact)]['evidence_ids'] = []
        (_, review_errors), _ = decide_compact(case, compact)
        self.assertTrue(any('sin evidencia verificable' in e for e in review_errors))

    def test_stale_candidate_id_blocks_every_reference(self):
        case, compact = self.compact_case()
        compact['sql_candidate_id'] = 'sql-otro-candidato'
        (_, review_errors), _ = decide_compact(case, compact)
        implemented = sum(1 for v in compact['rules'].values() if v['status'] == 'implemented')
        self.assertGreaterEqual(sum('sin evidencia verificable' in e for e in review_errors), implemented)

    def test_evidence_not_in_the_sql_or_only_in_a_literal_blocks(self):
        case, compact = self.compact_case()
        rule = self.implemented_rule(compact)
        compact['evidence'].append({'id': 'E900', 'line_from': 1, 'line_to': 1, 'code': 'c.no_existe > 1'})
        compact['rules'][rule]['evidence_ids'] = ['E900']
        (_, review_errors), _ = decide_compact(case, compact)
        self.assertTrue(any('sin evidencia verificable' in e for e in review_errors))
        case, compact = self.compact_case()
        rule = self.implemented_rule(compact)
        compact['evidence'].append({'id': 'E901', 'line_from': 1, 'line_to': 3, 'code': 'Sin asignar'})
        compact['rules'][rule]['evidence_ids'] = ['E901']
        (_, review_errors), _ = decide_compact(case, compact)
        self.assertTrue(any('sin evidencia verificable' in e for e in review_errors))

    def test_reasons_stay_mandatory_for_the_other_statuses(self):
        for status, expected in (('not_applicable', 'no aplicable sin motivo'), ('not_implemented', 'sin motivo')):
            with self.subTest(status):
                case, compact = self.compact_case()
                rule = self.implemented_rule(compact)
                compact['rules'][rule].update(status=status, reason='')
                (_, review_errors), _ = decide_compact(case, compact)
                self.assertTrue(any(expected in e for e in review_errors), review_errors)
        case, compact = self.compact_case()
        compact['rules'][self.implemented_rule(compact)].update(status='undetermined', reason='')
        (_, review_errors), _ = decide_compact(case, compact)
        self.assertTrue(any('indeterminada' in e and 'sin motivo' in e for e in review_errors))

    def test_not_implemented_without_evidence_is_not_an_sql_defect(self):
        case, compact = self.compact_case()
        compact['rules'][self.implemented_rule(compact)].update(status='not_implemented', reason='falta', evidence_ids=[])
        (sql_errors, review_errors), _ = decide_compact(case, compact)
        self.assertEqual(sql_errors, [])
        self.assertTrue(any('Negación documental sin evidencia' in e for e in review_errors))

    def test_reasons_only_blanked_for_implemented(self):
        for case in CASES:
            compact = pm.compactar(case['review'], case['sql_candidate_id'])
            for key, decision in case['review']['rules'].items():
                expected = '' if decision['status'] == 'implemented' else decision['reason']
                self.assertEqual(compact['rules'][key]['reason'], expected)

    def test_strict_schema_requires_every_rule_and_assertion(self):
        from openai.lib._pydantic import to_strict_json_schema
        items, assertions = items_of(CASES[0])
        rule_ids, assertion_ids = [i['id'] for i in items], [a['id'] for a in assertions]
        schema = to_strict_json_schema(pm.formato_compacto(rule_ids, assertion_ids))
        rules_def = schema['$defs']['DocumentaryRuleDecisions']
        self.assertEqual(sorted(rules_def['required']), sorted(rule_ids))
        self.assertFalse(rules_def['additionalProperties'])
        self.assertEqual(sorted(schema['$defs']['ExhaustiveAssertionChecks']['required']), sorted(assertion_ids))
        self.assertEqual(sorted(schema['required']), ['evidence', 'exhaustive_assertions', 'rules', 'sql_candidate_id'])
        current = to_strict_json_schema(dcs.check_format(rule_ids, assertion_ids))
        self.assertLess(abs(len(json.dumps(schema)) - len(json.dumps(current))), 2000)  # el esquema no crece apreciablemente


if __name__ == '__main__':
    unittest.main(verbosity=2)
