"""E6 (tercera revalidación, R1): propagación de NULL frente a un CASE de constantes (sin red, LLM ni base).

Diagnóstico: `docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/diagnostico_e6_reval3/`. El SQL de R1
comparó el tiempo transcurrido (CASE con residuo NULL) con un CASE de objetivos por prioridad
(`> CASE WHEN c.priority = 'CRITICAL' THEN INTERVAL '2 hours' … ELSE NULL END`). `null_propagation` quedó `unknown`
porque solo se reconocía un número o `INTERVAL '<literal>'`, y la revisión por regla declaró indeterminadas las
condiciones de fechas ausentes o inconsistentes, en el original y en la reparación. Los dos SQL coinciden con la
referencia independiente v6 (matriz 30/30, complementos 7/7, contraejemplos E2 15/15): fue un falso rechazo.

Cambio acotado (`sql_operation_facts_service._comparison_span`): el otro operando también puede ser un CASE de
constantes: sin CASE anidado ni subconsulta, con todos sus resultados constantes del mismo tipo (números o
`INTERVAL '<literal>'`) y residuo ausente, NULL u otra constante de ese tipo. Su tipo es el de esas constantes, y los
operadores de comparación de esos tipos son STRICT (`diagnostico_e6_reval3/semantica_case_constantes.json`). El hecho
añade `compared_operand_can_be_null`. Sigue sin acreditar que las condiciones WHEN o las constantes sean las
documentadas, y ningún código determinista lo usa para aceptar. Las demás formas siguen `unknown`.

Encadena la batería anterior: ejecutar este fichero ejecuta toda la cadena.
"""
from verificar_dependencias_plan import *  # noqa: F401,F403

import hashlib
import importlib.util
import inspect
import json
import unittest
from pathlib import Path

import backend.app.services.sql_operation_facts_service as cc_facts

CC_R18 = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18')
CC_DIAG = CC_R18 / 'cierre_pre_mediciones' / 'diagnostico_e6_reval3'
CC_SALIDA = CC_R18 / 'cierre_pre_mediciones' / 'bateria_revalidacion_3' / 'salida'
CC_BASE_SHA = 'f9c82c401ff01bb03e3c04803708874adc17000eb4a6e508e10f7f972e1ce0fa'  # referencia_r19/indice.json
CC_OLD_REASON = 'uso distinto de una comparación con un número o un INTERVAL literal en un WHERE positivo'

CC_TARGET = ("CASE WHEN c.priority = 'CRITICAL' THEN INTERVAL '2 hours' WHEN c.priority = 'HIGH' THEN INTERVAL '8 hours' "
             "WHEN c.priority = 'MEDIUM' THEN INTERVAL '24 hours' WHEN c.priority = 'LOW' THEN INTERVAL '48 hours' "
             "ELSE NULL END")
CC_ELAPSED = ("(CASE WHEN c.status = 'CLOSED' AND c.closed_at IS NOT NULL AND c.created_at IS NOT NULL "
              "AND c.closed_at >= c.created_at THEN c.closed_at - c.created_at ELSE NULL END)")
CC_BASE = """SELECT COUNT(*) AS n
FROM support.cases AS c
WHERE c.priority = 'HIGH'
  AND {use}"""


def cc_load_base():
    path = CC_DIAG / 'base' / 'sql_operation_facts_service_r19.py'
    spec = importlib.util.spec_from_file_location('sql_operation_facts_service_r19', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()


CC_OLD, CC_OLD_SHA = cc_load_base()


def cc_contexts(module, sql):
    tokens = module._tokens(sql)
    return module._filter_contexts(tokens, module._depths(tokens))


def cc_propagation(sql):
    """null_propagation del CASE de valor (el que no decide por prioridad), esté a la izquierda o a la derecha."""
    contexts = [e for e in cc_contexts(cc_facts, sql) if 'priority' not in e['case']]
    return contexts[0]['null_propagation'] if contexts else None


def cc_log_candidates(path):
    prefix = '[SQL CANDIDATE] '
    return [json.loads(line[line.index(prefix) + len(prefix):])['sql']
            for line in Path(path).read_text(encoding='utf-8', errors='replace').splitlines() if prefix in line]


def cc_recorded_requests():
    """{sql: schema} de cada petición grabada a un revisor que recibió verified_facts."""
    found = {}
    for path in sorted(CC_R18.rglob('entradas.jsonl')):
        for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
            try:
                item = json.loads(line)
                body = item.get('body') or item
                content = json.loads(body['input'][-1]['content'])
            except (ValueError, TypeError, KeyError, AttributeError, IndexError):
                continue
            if isinstance(content, dict) and {'sql', 'schema', 'verified_facts'} <= set(content):
                found.setdefault(content['sql'], content['schema'])
    return found


def cc_corpus():
    """Todos los SQL grabados en revision_18: peticiones a revisores, candidatos de los logs y SQL de resultados."""
    corpus = set(cc_recorded_requests())
    for path in list(CC_R18.rglob('*.txt')) + list(CC_R18.rglob('*.log')):
        if path.stat().st_size < 50_000_000:
            try:
                corpus.update(cc_log_candidates(path))
            except (ValueError, KeyError):
                pass
    for path in CC_R18.rglob('resultado_interno.json'):
        data = json.loads(path.read_text(encoding='utf-8'))
        for step in ((data or {}).get('steps') or {}).values():
            sql = ((step or {}).get('result') or {}).get('generated_sql') if isinstance((step or {}).get('result'), dict) else None
            if sql:
                corpus.add(sql)
    return corpus


CC_CORPUS = sorted(cc_corpus())


def cc_is_case_comparison(entry):
    prop = entry['null_propagation']
    return prop['status'] == 'verified' and any(kind.startswith('case_of_') for kind in prop['compared_with'])


class CaseConstantesE6Tests(unittest.TestCase):
    """El fallo de E6 R1, reproducido sin red sobre los SQL exactos que recibió el revisor."""

    def test_recorded_requests_received_unknown(self):
        """Lo que recibió la revisión documental por regla en R1 (original y reparación), tal como se grabó."""
        calls = [json.loads(l) for l in (CC_SALIDA / 'R1' / 'registro' / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
        bodies = {json.loads(l)['attempt']: json.loads(l)['body'] for l in
                  (CC_SALIDA / 'R1' / 'registro' / 'entradas.jsonl').read_text(encoding='utf-8').splitlines()}
        reviews = [json.loads(bodies[c['attempt']]['input'][-1]['content']) for c in calls if c['format'] == 'DocumentaryRuleReview']
        self.assertEqual(len(reviews), 2)  # original y reparación única
        for review in reviews:
            elapsed = next(e for e in review['verified_facts']['filter_contexts'] if 'status' in e['case'])
            self.assertEqual(elapsed['null_propagation'], {'status': 'unknown', 'reason': CC_OLD_REASON})
            self.assertEqual(cc_contexts(CC_OLD, review['sql']), review['verified_facts']['filter_contexts'])
            after = next(e for e in cc_contexts(cc_facts, review['sql']) if 'status' in e['case'])
            self.assertEqual(after['null_propagation']['status'], 'verified')
            self.assertEqual(after['null_propagation']['compared_with'], ['case_of_interval_literals'])
            self.assertIs(after['null_propagation']['compared_operand_can_be_null'], True)
            self.assertEqual(after['null_propagation']['branch_columns_used_elsewhere'], [])
            self.assertEqual(after['context'], 'other')  # la etiqueta del contexto no cambia

    def test_diagnosis_sql_files_are_the_reviewed_candidates(self):
        from backend.app.services.sql_semantic_validator_service import sql_candidate
        expected = {'R1_original': 'sql-9db44fb9291875e1', 'R1_reparado': 'sql-c62a0a5cd83fc60d', 'R3_ejecutado': 'sql-5655da5e6ea821aa'}
        for name, candidate in expected.items():
            with self.subTest(name):
                sql = (CC_DIAG / 'sql' / f'{name}.sql').read_text(encoding='utf-8')
                self.assertEqual(sql_candidate(sql)['sql_candidate_id'], candidate)

    def test_all_recorded_case_comparisons_are_now_verified(self):
        """Las cinco formas CASE frente a CASE de objetivos grabadas (batería R3, revalidación 3 R1 y R2)."""
        forms = [sql for sql in CC_CORPUS if any(cc_is_case_comparison(e) for e in cc_contexts(cc_facts, sql))]
        self.assertEqual(len(forms), 5)
        for sql in forms:
            self.assertIn("INTERVAL '8 hours'", sql)
            self.assertTrue(all(e['null_propagation']['status'] == 'unknown'
                                for e in cc_contexts(CC_OLD, sql) if 'status' in e['case'] and 'priority' not in e['case']))

    def test_compared_case_entry_itself_is_unchanged(self):
        """El CASE de objetivos sigue con su propia entrada unknown: el hecho nuevo no lo acredita como regla."""
        sql = (CC_DIAG / 'sql' / 'R1_original.sql').read_text(encoding='utf-8')
        target = next(e for e in cc_contexts(cc_facts, sql) if 'priority' in e['case'])
        self.assertEqual(target['null_propagation'], {'status': 'unknown', 'reason': 'rama fuera del subconjunto estricto frente a NULL'})


class CaseConstantesFormasTests(unittest.TestCase):
    """Formas acreditadas: cerradas y enumeradas."""

    def test_operators_and_sides(self):
        for use in (f"{CC_ELAPSED} > {CC_TARGET}", f"{CC_ELAPSED} >= {CC_TARGET}", f"{CC_ELAPSED} < {CC_TARGET}",
                    f"{CC_ELAPSED} <= {CC_TARGET}", f"{CC_ELAPSED} = {CC_TARGET}", f"{CC_ELAPSED} <> {CC_TARGET}",
                    f"{CC_ELAPSED} != {CC_TARGET}", f"{CC_TARGET} < {CC_ELAPSED}", f"({CC_TARGET}) < {CC_ELAPSED}",
                    f"{CC_ELAPSED} > ({CC_TARGET})", f"{CC_ELAPSED} > (({CC_TARGET}))",
                    f"({CC_ELAPSED} > ({CC_TARGET})) IS TRUE", f"{CC_ELAPSED} > {CC_TARGET} IS TRUE"):
            with self.subTest(use):
                prop = cc_propagation(CC_BASE.format(use=use))
                self.assertEqual(prop['status'], 'verified', prop)
                self.assertEqual(prop['compared_with'], ['case_of_interval_literals'])
                self.assertIs(prop['compared_operand_can_be_null'], True)

    def test_nullability_of_the_compared_case(self):
        cases = {
            "CASE WHEN c.priority = 'HIGH' THEN INTERVAL '8 hours' END": True,  # sin ELSE: NULL
            "CASE WHEN c.priority = 'HIGH' THEN INTERVAL '8 hours' ELSE (NULL) END": True,
            "CASE WHEN c.priority = 'HIGH' THEN INTERVAL '8 hours' ELSE INTERVAL '24 hours' END": False,
            "CASE WHEN c.priority = 'HIGH' THEN (INTERVAL '8 hours') ELSE (INTERVAL '24 hours') END": False,
        }
        for target, nullable in cases.items():
            with self.subTest(target):
                prop = cc_propagation(CC_BASE.format(use=f"{CC_ELAPSED} > {target}"))
                self.assertEqual(prop['status'], 'verified', prop)
                self.assertIs(prop['compared_operand_can_be_null'], nullable)

    def test_case_of_numbers(self):
        sql = CC_BASE.format(use="(CASE WHEN c.closed_at IS NOT NULL THEN EXTRACT(EPOCH FROM c.closed_at - c.created_at) "
                                 "ELSE NULL END) > CASE WHEN c.priority = 'HIGH' THEN 28800 WHEN c.priority = 'LOW' THEN 172800.5 END")
        prop = cc_propagation(sql)
        self.assertEqual(prop['compared_with'], ['case_of_numbers'])
        self.assertIs(prop['compared_operand_can_be_null'], True)

    def test_plain_constants_keep_exact_previous_output(self):
        """Sin CASE comparado no aparece la clave nueva: la salida es idéntica a r19."""
        for use in (f"{CC_ELAPSED} > INTERVAL '8 hours'", f"INTERVAL '8 hours' < {CC_ELAPSED}",
                    "(CASE WHEN c.closed_at IS NOT NULL THEN EXTRACT(EPOCH FROM c.closed_at - c.created_at) ELSE NULL END) > 28800"):
            with self.subTest(use):
                sql = CC_BASE.format(use=use)
                self.assertEqual(cc_contexts(cc_facts, sql), cc_contexts(CC_OLD, sql))
                self.assertNotIn('compared_operand_can_be_null', cc_propagation(sql))

    def test_when_conditions_and_constants_are_not_accredited(self):
        """Un CASE comparado con constantes que no son las documentadas también se verifica: el hecho solo habla de NULL."""
        wrong = "CASE WHEN c.priority = 'HIGH' THEN INTERVAL '80 hours' WHEN c.status = 'X' THEN INTERVAL '1 hour' END"
        prop = cc_propagation(CC_BASE.format(use=f"{CC_ELAPSED} > {wrong}"))
        self.assertEqual(prop['status'], 'verified')
        self.assertNotIn('rules', prop)
        self.assertEqual(set(prop), {'status', 'branch_columns', 'uses', 'compared_with', 'residual_excluded',
                                     'compared_operand_can_be_null', 'branch_columns_used_elsewhere'})


class CaseConstantesNegativasTests(unittest.TestCase):
    """Todo lo que no es exactamente un CASE de constantes sigue unknown, con el motivo anterior."""

    def test_unsupported_compared_operands_stay_unknown(self):
        unsupported = {
            'resultado columna': "CASE WHEN c.priority = 'HIGH' THEN c.closed_at - c.created_at ELSE NULL END",
            'resultado cast': "CASE WHEN c.priority = 'HIGH' THEN '8 hours'::interval END",
            'resultado aritmético': "CASE WHEN c.priority = 'HIGH' THEN INTERVAL '8 hours' * 2 END",
            'resultado función': "CASE WHEN c.priority = 'HIGH' THEN make_interval(hours => 8) END",
            'resultado literal E': "CASE WHEN c.priority = 'HIGH' THEN INTERVAL E'8 hours' END",
            'resultado con calificador': "CASE WHEN c.priority = 'HIGH' THEN INTERVAL '8' HOUR END",
            'tipos mezclados': "CASE WHEN c.priority = 'HIGH' THEN INTERVAL '8 hours' ELSE 0 END",
            'número e intervalo en ramas': "CASE WHEN c.priority = 'HIGH' THEN 28800 WHEN c.priority = 'LOW' THEN INTERVAL '48 hours' END",
            'residuo columna': "CASE WHEN c.priority = 'HIGH' THEN INTERVAL '8 hours' ELSE c.closed_at - c.created_at END",
            'residuo NULL tipado': "CASE WHEN c.priority = 'HIGH' THEN INTERVAL '8 hours' ELSE NULL::interval END",
            'CASE anidado': "CASE WHEN c.priority = 'HIGH' THEN CASE WHEN c.status = 'OPEN' THEN INTERVAL '8 hours' END END",
            'subconsulta en WHEN': "CASE WHEN c.priority = (SELECT max(priority) FROM support.cases) THEN INTERVAL '8 hours' END",
            'subconsulta como resultado': "CASE WHEN c.priority = 'HIGH' THEN (SELECT INTERVAL '8 hours') END",
            'COALESCE del CASE': f"COALESCE({CC_TARGET}, INTERVAL '8 hours')",
            'aritmética tras el CASE': f"{CC_TARGET} + INTERVAL '1 hour'",
            'paréntesis desequilibrados': f"({CC_TARGET}",
        }
        for name, target in unsupported.items():
            with self.subTest(name):
                try:
                    prop = cc_propagation(CC_BASE.format(use=f"{CC_ELAPSED} > {target}"))
                except ValueError:
                    continue  # el SQL no se puede delimitar: ninguna acreditación
                self.assertIsNotNone(prop, name)
                self.assertEqual(prop['status'], 'unknown', prop)
                self.assertNotIn('residual_excluded', prop)

    def test_compared_case_on_the_left_needs_its_own_opening_parentheses(self):
        """Mutante superviviente «paréntesis de apertura sin comprobar»: con un `)` tras el END que no abre ningún paréntesis
        justo antes del CASE, el tramo estaría mal delimitado; sigue unknown. Una llamada a función tampoco es un CASE de
        constantes."""
        for use in (f"- CASE WHEN c.priority = 'HIGH' THEN INTERVAL '8 hours' END) < {CC_ELAPSED}",
                    f"NOT CASE WHEN c.priority = 'HIGH' THEN INTERVAL '8 hours' END) < {CC_ELAPSED}",
                    f"abs(CASE WHEN c.priority = 'HIGH' THEN 1 END) < {CC_ELAPSED}"):
            with self.subTest(use):
                prop = cc_propagation(CC_BASE.format(use=use))
                self.assertIsNotNone(prop)
                self.assertEqual(prop['status'], 'unknown', prop)

    def test_nested_case_in_a_when_condition_stays_unknown(self):
        """El CASE anidado queda fuera también en una condición WHEN. La guarda explícita es redundante con la comprobación
        de resultados (el THEN interno arrastra su END y nunca es una sola constante): mutante equivalente, documentado."""
        for use in (f"{CC_ELAPSED} > CASE WHEN (CASE WHEN c.status = 'OPEN' THEN true END) THEN INTERVAL '8 hours' END",
                    f"{CC_ELAPSED} > CASE WHEN (CASE WHEN c.status = 'OPEN' THEN 1 END) = 1 THEN 28800 END"):
            with self.subTest(use):
                self.assertEqual(cc_propagation(CC_BASE.format(use=use))['status'], 'unknown')

    def test_contexts_outside_a_positive_where_stay_unknown(self):
        unsupported = {
            'NOT': f"NOT ({CC_ELAPSED} > {CC_TARGET})",
            'OR al mismo nivel': f"({CC_ELAPSED} > {CC_TARGET} OR c.status = 'OPEN')",
            'IS DISTINCT FROM': f"{CC_ELAPSED} IS DISTINCT FROM {CC_TARGET}",
            'IS FALSE': f"({CC_ELAPSED} > {CC_TARGET}) IS FALSE",
            'COALESCE del valor': f"COALESCE({CC_ELAPSED}, INTERVAL '0') > {CC_TARGET}",
        }
        for name, use in unsupported.items():
            with self.subTest(name):
                prop = cc_propagation(CC_BASE.format(use=use))
                self.assertIsNotNone(prop, name)
                self.assertEqual(prop['status'], 'unknown', prop)

    def test_left_value_rules_are_unchanged(self):
        """La ampliación solo toca el operando comparado: una rama no estricta o un residuo no nulo siguen fuera."""
        sql = CC_BASE.format(use="(CASE WHEN c.status = 'OPEN' THEN COALESCE(c.closed_at, CURRENT_TIMESTAMP) - c.created_at "
                                 f"ELSE NULL END) > {CC_TARGET}")
        self.assertEqual(cc_propagation(sql), {'status': 'unknown', 'reason': 'rama fuera del subconjunto estricto frente a NULL'})
        sql = CC_BASE.format(use=f"(CASE WHEN c.closed_at IS NOT NULL THEN c.closed_at - c.created_at ELSE INTERVAL '0' END) > {CC_TARGET}")
        self.assertFalse(any('closed_at' in e['case'] for e in cc_contexts(cc_facts, sql)))

    def test_two_value_cases_compared_with_each_other_stay_unknown(self):
        """Un CASE de columnas a cada lado no es un CASE de constantes."""
        other = "(CASE WHEN c.status = 'OPEN' THEN c.updated_at - c.created_at ELSE NULL END)"
        sql = CC_BASE.format(use=f"{CC_ELAPSED} > {other}")
        self.assertTrue(all(e['null_propagation']['status'] == 'unknown' for e in cc_contexts(cc_facts, sql)))


class CaseConstantesConservacionTests(unittest.TestCase):

    def test_base_snapshot_is_reference_r19(self):
        self.assertEqual(CC_OLD_SHA, CC_BASE_SHA)
        index = json.loads((CC_R18 / 'integracion' / 'referencia_r19' / 'indice.json').read_text(encoding='utf-8'))
        self.assertEqual(index['code']['backend/app/services/sql_operation_facts_service.py'], CC_BASE_SHA)

    def test_recorded_sql_corpus_only_changes_in_case_comparisons(self):
        """Cada SQL grabado en revision_18 da los mismos filter_contexts que r19, salvo las entradas que pasan a
        verified por comparar con un CASE de constantes; en ellas solo cambia null_propagation."""
        self.assertGreater(len(CC_CORPUS), 60)
        changed = 0
        for sql in CC_CORPUS:
            try:
                before = cc_contexts(CC_OLD, sql)
            except ValueError:
                with self.assertRaises(ValueError):
                    cc_contexts(cc_facts, sql)
                continue
            after = cc_contexts(cc_facts, sql)
            self.assertEqual(len(before), len(after))
            for old, new in zip(before, after):
                if old == new:
                    continue
                changed += 1
                self.assertTrue(cc_is_case_comparison(new), new)
                self.assertEqual(old['null_propagation'], {'status': 'unknown', 'reason': CC_OLD_REASON})
                self.assertEqual({k: v for k, v in old.items() if k != 'null_propagation'},
                                 {k: v for k, v in new.items() if k != 'null_propagation'})
        self.assertEqual(changed, 5)

    def test_whole_operation_facts_unchanged_outside_null_propagation(self):
        for sql, schema in cc_recorded_requests().items():
            with self.subTest(sql[:60]):
                before, after = CC_OLD.operation_facts(sql, schema), cc_facts.operation_facts(sql, schema)
                strip = lambda facts: {k: v for k, v in facts.items() if k != 'filter_contexts'}
                self.assertEqual(strip(before), strip(after))

    def test_no_deterministic_consumer_and_prompt_unchanged(self):
        import backend.app.services.documentary_rule_check_service as dcs
        import backend.app.services.sql_semantic_validator_service as svs
        self.assertEqual(inspect.getsource(dcs).count('null_propagation'), 1)
        for module in (dcs, svs):
            source = inspect.getsource(module)
            self.assertNotIn('compared_operand_can_be_null', source)
            self.assertNotIn("['null_propagation']", source)
            self.assertNotIn("get('null_propagation')", source)
            self.assertNotIn('get("null_propagation")', source)
        services = Path('backend/app/services')
        users = [p.name for p in services.glob('*.py') if 'compared_operand_can_be_null' in p.read_text(encoding='utf-8')]
        self.assertEqual(users, ['sql_operation_facts_service.py'])

    def test_postgres_semantics_recorded(self):
        """Semántica registrada en solo lectura (comprobar_semantica_case_constantes.py), sin conexión en esta prueba."""
        data = json.loads((CC_DIAG / 'semantica_case_constantes.json').read_text(encoding='utf-8'))
        self.assertEqual(data['tipo_del_case']['rows'], [['interval', 'interval', 'numeric']])
        self.assertTrue(all(row[2] is True for row in data['operadores_strict']['rows']))
        self.assertEqual(len(data['operadores_strict']['rows']), 24)
        self.assertTrue(all(all(row[1:]) for row in data['null_frente_al_case_por_rama']['rows']))
        self.assertEqual(data['filas_que_pasan_el_where']['rows'], [[2]])
        self.assertEqual(data['contraejemplos_fuera_de_la_forma']['rows'], [[True, True]])


if __name__ == '__main__':
    unittest.main(verbosity=2)
