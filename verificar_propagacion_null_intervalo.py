"""M1 (latencia de E6): propagación de NULL de un CASE de intervalo comparado con INTERVAL '<literal>'.

Diagnóstico: `integracion/latencia_e6/DIAGNOSTICO.md`. En 4/4 ejecuciones grabadas de E6, el 1.er candidato
`(CASE … ELSE NULL END) > INTERVAL '8 hours'` recibió `null_propagation: unknown` («uso distinto de una comparación
con un número…») y la comprobación por regla fue no concluyente.

Cambio acotado (`sql_operation_facts_service._comparison_span`): además de un número, la constante de la comparación
puede ser `INTERVAL '<literal simple>'`, con los operadores = <> != < > <= >= (STRICT para interval en PostgreSQL,
comprobado en `latencia_e6/semantica_pg.json`), a cualquier lado y en una conjunción de un WHERE positivo. Las demás
formas siguen `unknown`. El hecho solo acredita la exclusión por NULL (`residual_excluded`), nunca que las
condiciones WHEN implementen reglas documentadas; ningún código determinista lo usa para aceptar.

Encadena la batería anterior: ejecutar este fichero ejecuta toda la cadena.
"""
from verificar_fragmentos_planificador import *  # noqa: F401,F403

import inspect
import json
import unittest
from pathlib import Path

import backend.app.services.sql_operation_facts_service as facts_service

B = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18')
OLD_REASON = 'uso distinto de una comparación con un número en un WHERE positivo'


def _guard_reviews(run):
    calls = [json.loads(l) for l in (run / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
    entries = [json.loads(l) for l in (run / 'entradas.jsonl').read_text(encoding='utf-8').splitlines()]
    return [json.loads(e['input'][-1]['content']) for c, e in zip(calls, entries) if c['format'] == 'DocumentaryRuleReview']


def _http_reviews(run):
    calls = [json.loads(l) for l in (run / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
    bodies = {json.loads(l)['attempt']: json.loads(l)['body'] for l in
              (run / 'entradas.jsonl').read_text(encoding='utf-8').splitlines()}
    return [json.loads(bodies[c['attempt']]['input'][-1]['content']) for c in calls
            if c['format'] == 'DocumentaryRuleReview']


def recorded_reviews():
    """{nombre: [petición de cada comprobación por regla]} de las ejecuciones grabadas de E6."""
    return {'E3a': _guard_reviews(B / 'e3/ejecucion_2/salida/e3a'),
            'V1': _guard_reviews(B / 'integracion/v1v2_b/salida/V1_e6_extraccion'),
            'V2': _guard_reviews(B / 'integracion/v1v2_b/salida/V2_e6_cache'),
            'H1': _http_reviews(B / 'integracion/validacion_http/salida/registro')}


def manual_2_first_candidate():
    lines = (B / 'integracion/prueba_frontend/ejecucion_2/servidor_8001_utf8.log').read_text(encoding='utf-8').splitlines()
    prefix = '[SQL CANDIDATE] '
    return json.loads(next(l for l in lines if l.startswith(prefix))[len(prefix):])['sql']


REVIEWS = recorded_reviews()
SCHEMA = REVIEWS['H1'][0]['schema']
CASE_CANDIDATES = {name: REVIEWS[name][0] for name in ('E3a', 'V2', 'H1')}

BASE = """SELECT COUNT(*) AS n
FROM support.cases AS c
WHERE c.priority = 'HIGH'
  AND {use}"""
CASE = ("(CASE WHEN c.status = 'CLOSED' AND c.closed_at IS NOT NULL AND c.created_at IS NOT NULL "
        "AND c.closed_at >= c.created_at THEN c.closed_at - c.created_at ELSE NULL END)")


def propagation(sql):
    contexts = facts_service.operation_facts(sql, SCHEMA)['filter_contexts']
    return contexts[0]['null_propagation'] if contexts else None


class PropagacionNullIntervaloTests(unittest.TestCase):

    # ------------------------------------------------------------ candidatos grabados

    def test_recorded_case_candidates_were_unknown_and_are_now_verified(self):
        for name, review in CASE_CANDIDATES.items():
            with self.subTest(name):
                before = review['verified_facts']['filter_contexts'][0]['null_propagation']
                self.assertEqual(before, {'status': 'unknown', 'reason': OLD_REASON})  # lo que recibió el revisor
                after = facts_service.operation_facts(review['sql'], review['schema'])['filter_contexts']
                self.assertEqual(len(after), 1)
                self.assertEqual(after[0]['context'], 'other')  # la etiqueta no cambia
                prop = after[0]['null_propagation']
                self.assertEqual(prop['status'], 'verified')
                self.assertEqual(prop['compared_with'], ['interval_literal'])
                self.assertTrue(prop['residual_excluded'])
                self.assertEqual(len(prop['branch_columns']), 2)  # rama abierta y rama cerrada

    def test_manual_run_2_first_candidate_is_now_verified(self):
        sql = manual_2_first_candidate()
        self.assertIn("ELSE NULL", sql)
        self.assertEqual(propagation(sql)['status'], 'verified')

    def test_accepted_recorded_forms_are_unchanged(self):
        # Forma booleana (V1 y la reparación de V2): sin CASE residual, sin entradas.
        self.assertEqual(facts_service.operation_facts(REVIEWS['V1'][0]['sql'], SCHEMA)['filter_contexts'], [])
        self.assertEqual(facts_service.operation_facts(REVIEWS['V2'][1]['sql'], SCHEMA)['filter_contexts'], [])
        # Plantillas de reparación explícita (E3a y H1): siguen como las recibió el revisor.
        for name in ('E3a', 'H1'):
            with self.subTest(name):
                review = REVIEWS[name][1]
                self.assertEqual(facts_service.operation_facts(review['sql'], review['schema'])['filter_contexts'],
                                 review['verified_facts']['filter_contexts'])

    # ------------------------------------------------------------ formas acreditadas

    def test_supported_operators_and_literal_on_either_side(self):
        for use in (f"{CASE} > INTERVAL '8 hours'", f"{CASE} >= INTERVAL '8 hours'", f"{CASE} < INTERVAL '8 hours'",
                    f"{CASE} <= INTERVAL '8 hours'", f"{CASE} = INTERVAL '8 hours'", f"{CASE} <> INTERVAL '8 hours'",
                    f"{CASE} != INTERVAL '8 hours'", f"INTERVAL '8 hours' < {CASE}", f"{CASE} > INTERVAL '8 hours' IS TRUE"):
            with self.subTest(use):
                prop = propagation(BASE.format(use=use))
                self.assertEqual(prop['status'], 'verified', prop)
                self.assertEqual(prop['compared_with'], ['interval_literal'])

    def test_numbers_keep_their_previous_behaviour(self):
        sql = BASE.format(use="(CASE WHEN c.closed_at IS NOT NULL THEN EXTRACT(EPOCH FROM c.closed_at - c.created_at) "
                              "ELSE NULL END) > 28800")
        self.assertEqual(propagation(sql)['compared_with'], ['number'])

    # ------------------------------------------------------------ formas no soportadas: siguen desconocidas

    def test_unsupported_forms_stay_unknown(self):
        unsupported = {
            'NOT': f"NOT ({CASE} > INTERVAL '8 hours')",
            'OR al mismo nivel': f"({CASE} > INTERVAL '8 hours' OR c.status = 'OPEN')",
            'COALESCE del CASE': f"COALESCE({CASE}, INTERVAL '0') > INTERVAL '8 hours'",
            'IS DISTINCT FROM': f"{CASE} IS DISTINCT FROM INTERVAL '8 hours'",
            'IS NOT NULL': f"{CASE} IS NOT NULL",
            'comparación con columna': f"{CASE} > c.updated_at - c.created_at",
            'cast de literal': f"{CASE} > '8 hours'::interval",
            'INTERVAL con calificador': f"{CASE} > INTERVAL '8' HOUR",
            'aritmética tras el literal': f"{CASE} > INTERVAL '8 hours' * 2",
            'aritmética sobre el CASE': f"{CASE} + INTERVAL '1 hour' > INTERVAL '8 hours'",
            'literal E': f"{CASE} > INTERVAL E'8 hours'",
            'literal U&': f"{CASE} > INTERVAL U&'8 hours'",
            'literal con dólares': f"{CASE} > INTERVAL $$8 hours$$",
            'función': f"{CASE} > make_interval(hours => 8)",
        }
        for name, use in unsupported.items():
            with self.subTest(name):
                prop = propagation(BASE.format(use=use))
                self.assertIsNotNone(prop, name)
                self.assertEqual(prop['status'], 'unknown', prop)
                self.assertNotIn('residual_excluded', prop)

    def test_unrecognized_branch_stays_unknown(self):
        sql = BASE.format(use="(CASE WHEN c.status = 'OPEN' THEN COALESCE(c.closed_at, CURRENT_TIMESTAMP) - c.created_at "
                              "ELSE NULL END) > INTERVAL '8 hours'")
        self.assertEqual(propagation(sql), {'status': 'unknown',
                                            'reason': 'rama fuera del subconjunto estricto frente a NULL'})

    def test_non_null_residual_is_not_a_null_propagation_context(self):
        sql = BASE.format(use="(CASE WHEN c.closed_at IS NOT NULL THEN c.closed_at - c.created_at "
                              "ELSE INTERVAL '0' END) > INTERVAL '8 hours'")
        self.assertIsNone(propagation(sql))  # sin residuo FALSE/NULL no hay entrada

    # ------------------------------------------------------------ alcance del hecho

    def test_verified_exclusion_does_not_accredit_the_when_conditions(self):
        """Un CASE con guardas incompletas (sin comprobar que el cierre no sea anterior a la creación) también se
        verifica: el hecho solo dice que las filas sin rama quedan fuera, no que las guardas cumplan las reglas."""
        incomplete = BASE.format(use="(CASE WHEN c.status = 'CLOSED' THEN c.closed_at - c.created_at ELSE NULL END) "
                                     "> INTERVAL '8 hours'")
        self.assertEqual(propagation(incomplete)['status'], 'verified')
        import backend.app.services.documentary_rule_check_service as dcs
        source = inspect.getsource(dcs)
        prompt_mentions = source.count('null_propagation')
        self.assertEqual(prompt_mentions, 1)  # solo en el texto del contrato del revisor
        self.assertIn('eso no acredita los datos inconsistentes', ' '.join(source.split()))
        import backend.app.services.sql_semantic_validator_service as vm_
        code = inspect.getsource(vm_)
        self.assertNotIn("['null_propagation']", code)  # ninguna decisión determinista lo consulta
        self.assertNotIn('.get("null_propagation")', code)
        self.assertNotIn(".get('null_propagation')", code)


if __name__ == '__main__':
    unittest.main(verbosity=2)
