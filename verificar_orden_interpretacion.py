"""E6, revisión 12, Q3 (opción B): orden resuelto por política de interpretación.

Un issue de ordering solo se resuelve si el plan interpretó que no se pidió
orden (none_by_interpretation, superadas las comprobaciones que solo
degradan), el ORDER BY solo presenta (hecho estructural) y el revisor no aporta
una cita de orden pedido. Se registra como política de interpretación, nunca
como prueba. explicit, implicit_selection y undetermined siguen bloqueando, y
Q3 no resuelve campos, etiquetas, selección, cardinalidad ni otros aspectos.
"""
from verificar_contradicciones_operacion import *  # noqa: F401,F403

import contextlib
import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import backend.app.services.sql_semantic_validator_service as vm
from backend.app.services import ordering_request_service as orq
from backend.app.services.sql_service import SQLService
from backend.app.services.text_to_sql_service import OrderingRequest, ordering_decision_for

E6_QUESTION = ("Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA "
               "por cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como "
               "«Sin asignar».")
# Salida de esta petición registrada en 0c09a753accd (agrupación y etiqueta, sin orden).
E6_CONTEXT = {"current_output_texts": [
    "por cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar»",
    "Agrupar por agente asignado, incluyendo los casos sin agente como «Sin asignar»."],
    "previous_request_output": False}
FIVE = "Muestra las últimas cinco facturas de Atlas."


def declared(kind, *quotes, source='current_question'):
    return {"kind": kind, "evidence": [{"source": source, "quote": quote} for quote in quotes], "rationale": "r"}


def decide(kind, question, context=E6_CONTEXT, *quotes, source='current_question'):
    return orq.ordering_decision(declared(kind, *quotes, source=source), question, context)


class OrderingDecisionTests(unittest.TestCase):
    """Clase efectiva, procedencia y degradación (sin LLM)."""

    def test_grouping_question_without_order_is_an_interpretation_not_a_proof(self):
        decision = decide('none_by_interpretation', E6_QUESTION)
        self.assertEqual((decision['effective'], decision['basis']), ('none_by_interpretation', 'llm_interpretation'))
        self.assertEqual(decision['consistency_checks'], {
            'ordering_terms_in_question': [], 'ordering_terms_in_current_output': [],
            'previous_request_output': False, 'context_available': True})

    def test_last_five(self):
        selection = decide('implicit_selection', FIVE, E6_CONTEXT, 'las últimas cinco')
        self.assertEqual((selection['effective'], selection['basis']), ('implicit_selection', 'user_literal'))
        self.assertTrue(selection['evidence'][0]['verified'])
        as_none = decide('none_by_interpretation', FIVE)
        self.assertEqual((as_none['effective'], as_none['consistency_checks']['ordering_terms_in_question']),
                         ('undetermined', ['ultimas']))
        not_literal = decide('implicit_selection', FIVE, E6_CONTEXT, 'últimas 5')
        self.assertEqual((not_literal['effective'], not_literal['evidence'][0]['verified']), ('undetermined', False))

    def test_inherited_order(self):
        follow_up = {"current_output_texts": [], "previous_request_output": True}
        self.assertEqual(decide('none_by_interpretation', '¿Y solo los abiertos?', follow_up)['effective'],
                         'undetermined')
        same = decide('explicit', 'Solo los abiertos, en el mismo orden', follow_up, 'en el mismo orden')
        self.assertEqual((same['effective'], same['basis']), ('explicit', 'user_literal'))
        inherited = decide('explicit', '¿Y solo los abiertos?', follow_up, 'ordenados por fecha de creación',
                           source='previous_request_output')
        self.assertEqual(inherited['effective'], 'undetermined')

    def test_presentation_change(self):
        question = 'Muéstralos con el nombre del agente en vez del identificador'
        without = {"current_output_texts": ['con el nombre del agente en vez del identificador'],
                   "previous_request_output": False}
        self.assertEqual(decide('none_by_interpretation', question, without)['effective'], 'none_by_interpretation')
        after_output = dict(without, previous_request_output=True)
        self.assertEqual(decide('none_by_interpretation', question, after_output)['effective'], 'undetermined')
        ordered_output = dict(without, current_output_texts=['Ordenar por nombre del agente.'])
        self.assertEqual(decide('none_by_interpretation', question, ordered_output)['effective'], 'undetermined')

    def test_only_demotes_and_missing_declaration_or_context_is_undetermined(self):
        self.assertEqual(decide('none_by_interpretation', '¿Cuántas órdenes de compra hay?')['effective'],
                         'undetermined')  # falso positivo léxico: solo bloquea
        self.assertEqual(decide('none_by_interpretation', E6_QUESTION, None)['effective'], 'undetermined')
        self.assertEqual(orq.ordering_decision(None, E6_QUESTION, E6_CONTEXT)['effective'], 'undetermined')
        self.assertEqual(decide('undetermined', E6_QUESTION)['effective'], 'undetermined')
        self.assertEqual(decide('explicit', E6_QUESTION)['effective'], 'undetermined')  # explícito sin cita

    def test_context_reaches_the_decision_only_inside_its_request_and_step(self):
        plan = SimpleNamespace(ordering=OrderingRequest(kind='none_by_interpretation', evidence=[], rationale='r'))
        payload = {'current_question': E6_QUESTION}
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ordering_decision_for(plan, payload)['effective'], 'undetermined')

            @orq.ordering_context_scope
            def request():
                orq.remember_step_context('step_2', E6_CONTEXT)
                with orq.step_ordering_context('step_2'):
                    inside = ordering_decision_for(plan, payload)['effective']
                with orq.step_ordering_context('otro'):
                    other = ordering_decision_for(plan, payload)['effective']
                return inside, other
            self.assertEqual(request(), ('none_by_interpretation', 'undetermined'))
            # Al terminar la petición no queda contexto.
            with orq.step_ordering_context('step_2'):
                self.assertEqual(ordering_decision_for(plan, payload)['effective'], 'undetermined')

    def test_state_context_is_built_from_current_and_previous_output(self):
        candidate = {"request_output": {"s": {"k": {"statement": "Agrupar por agente.", "evidence_quote": "por agente"}}}}
        self.assertEqual(orq.step_context_from_state(candidate, {"request_output": {"x": {}}}, 's'),
                         {"current_output_texts": ["por agente", "Agrupar por agente."],
                          "previous_request_output": True})
        self.assertEqual(orq.step_context_from_state({}, {}, 's'),
                         {"current_output_texts": [], "previous_request_output": False})


def ordering_issue(claim='unrequested_order', quote=None):
    return {"aspect": "ordering", "entity": None, "reason": "orden por a.agent_name (simulado)",
            "ordering_claim": claim, "request_quote": quote}


def bare_review(*issues):
    return {"valid": False, "errors": [], "issues": list(issues), "grouping_kind": "none",
            "entity_grouping_checks": [], "documentary_rule_checks": []}


def review_with_ordering(review, decision, sql=REPAIRED, question=E6_QUESTION):
    reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(
        side_effect=lambda **kwargs: SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(review))))))
    log = io.StringIO()
    error = None
    with contextlib.redirect_stdout(log):
        try:
            vm.validate_sql_operation(reviewer, question, USER_SCOPE, SCHEMA, sql, [], 'cobalto',
                                      dependency_context=DEPENDENCY, ordering_decision=decision)
        except ValueError as exc:
            error = str(exc)
    lines = log.getvalue().splitlines()
    policy = [json.loads(line.split('] ', 1)[1]) for line in lines
              if line.startswith('[SQL OPERATION RESOLVED BY INTERPRETATION POLICY]')]
    proofs = [json.loads(line.split('] ', 1)[1]) for line in lines
              if line.startswith('[SQL OPERATION CONTRADICTION RESOLVED]')]
    return error, policy, proofs


NONE = decide('none_by_interpretation', E6_QUESTION)


class OrderingPolicyResolutionTests(unittest.TestCase):
    """Se resuelve solo con las tres condiciones, y se rotula como política."""

    def test_resolved_and_recorded_as_interpretation_policy(self):
        for claim in ('unrequested_order', 'order_not_respected'):
            with self.subTest(claim=claim):
                error, policy, proofs = review_with_ordering(bare_review(ordering_issue(claim)), NONE)
                self.assertIsNone(error)
                self.assertEqual(proofs, [])
                [item] = policy
                self.assertEqual((item['aspect'], item['resolution']), ('ordering', 'interpretation_policy'))
                self.assertIn('no demuestra', item['not_a_proof'])
                self.assertEqual(item['basis']['plan_ordering']['basis'], 'llm_interpretation')
                self.assertIs(item['basis']['ordering_context']['presentation_only'], True)

    def test_typed_real_run_shape(self):
        # identidad (prueba) + orden (política) + etiqueta «Sin asignar» (presentation):
        # la etiqueta sigue bloqueando.
        review = bare_review(identity_issue(), ordering_issue(),
                             {"aspect": "presentation", "entity": None, "reason": "etiqueta ambigua"})
        error, policy, proofs = review_with_ordering(review, NONE)
        self.assertIn('[presentation] etiqueta ambigua', error)
        self.assertNotIn('orden por a.agent_name', error)
        self.assertEqual(([item['aspect'] for item in policy], [item['aspect'] for item in proofs]),
                         (['ordering'], ['identity_merge']))


class OrderingPolicyBlockingTests(unittest.TestCase):
    """Todo lo demás sigue bloqueando."""

    def assert_blocks(self, review, decision, sql=REPAIRED, question=E6_QUESTION):
        error, policy, _ = review_with_ordering(review, decision, sql, question)
        self.assertIsNotNone(error)
        self.assertEqual(policy, [])
        return error

    def test_explicit_implicit_selection_undetermined_and_missing_decision_block(self):
        five_sql = REPAIRED.replace('ORDER BY a.agent_name ASC NULLS FIRST;', 'ORDER BY a.agent_name ASC;')
        for name, decision in {
            'explicit': decide('explicit', E6_QUESTION, E6_CONTEXT, 'por cada agente asignado'),
            'implicit_selection': decide('implicit_selection', FIVE, E6_CONTEXT, 'las últimas cinco'),
            'undetermined': decide('undetermined', E6_QUESTION),
            'degradado_por_salida_previa': decide('none_by_interpretation', E6_QUESTION,
                                                  dict(E6_CONTEXT, previous_request_output=True)),
            'sin_decision': None,
        }.items():
            with self.subTest(name):
                self.assertIn('[ordering]', self.assert_blocks(bare_review(ordering_issue()), decision, five_sql))

    def test_reviewer_quote_or_other_claims_block(self):
        cases = {
            'cita_literal': ordering_issue(quote='por cada agente asignado'),
            'cita_no_literal': ordering_issue(quote='ordenados por agente'),
            'selection_order': ordering_issue('selection_order'),
            'sin_claim': ordering_issue(None),
            # Revisión 16: un reparo de orden sin tipo va como aspect=other y sigue bloqueando.
            'aspect_other': {**ordering_issue(None), 'aspect': 'other'},
        }
        for name, issue in cases.items():
            with self.subTest(name):
                self.assert_blocks(bare_review(issue), NONE)
        # ordering_claim='other' ya no es un valor del esquema: el revisor no puede emitirlo.
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            vm.OperationIssue.model_validate(ordering_issue('other'))

    def test_row_selecting_or_missing_order_by_block(self):
        limited = REPAIRED.replace('ORDER BY a.agent_name ASC NULLS FIRST;', 'ORDER BY a.agent_name ASC NULLS FIRST LIMIT 10;')
        unordered = REPAIRED.replace('\nORDER BY a.agent_name ASC NULLS FIRST;', ';')
        for name, sql in {'limit': limited, 'sin_order_by': unordered}.items():
            with self.subTest(name):
                self.assert_blocks(bare_review(ordering_issue()), NONE, sql)

    def test_q3_never_resolves_other_aspects(self):
        for aspect in ('presentation', 'output_fields', 'selection', 'cardinality', 'operation',
                       'schema', 'requested_entity', 'other'):
            with self.subTest(aspect):
                issue = {"aspect": aspect, "entity": 'support.agents' if aspect == 'requested_entity' else None,
                         "reason": "orden y etiquetas (simulado)", "ordering_claim": "unrequested_order",
                         "request_quote": None}
                self.assertIn(f'[{aspect}', self.assert_blocks(bare_review(issue), NONE))

    def test_valid_false_without_issues_still_blocks(self):
        self.assertIn('Operación no validada', self.assert_blocks(bare_review(), NONE))


class OrderingPlumbingTests(unittest.TestCase):
    """La decisión llega a la revisión de operación, también tras la reparación."""

    def test_repaired_generation_keeps_the_original_decision(self):
        decision = {"effective": "none_by_interpretation", "basis": "llm_interpretation"}
        original = SimpleNamespace(answerable=True, sql='SELECT 1', structured_query=None, tables_used=[],
                                   explanation='e')
        object.__setattr__(original, '_ordering_decision', decision)
        repaired = SimpleNamespace(answerable=True, sql='SELECT 2', structured_query=None, tables_used=[],
                                   explanation='e')
        service = SQLService.__new__(SQLService)
        service.text_to_sql = SimpleNamespace(generate=Mock(return_value=original), repair=Mock(return_value=repaired))
        seen = []

        def execute(generation, **kwargs):
            seen.append(getattr(generation, '_ordering_decision', None))
            if len(seen) == 1:
                raise ValueError('rechazo simulado')
            return {'tables_used': [], 'columns': [], 'rows': [], 'row_count': 0, 'returned_row_count': 0,
                    'total_row_count': 0, 'truncated': False}
        service._execute_checked = execute
        with contextlib.redirect_stdout(io.StringIO()):
            service.ask('pregunta', 'cobalto')
        self.assertEqual(seen, [decision, decision])

    def test_full_sql_path_forwards_the_decision(self):
        captured = {}
        original = vm.validate_sql_operation

        def spy(*args, **kwargs):
            captured.update(kwargs)
        vm.validate_sql_operation = spy
        self.addCleanup(setattr, vm, 'validate_sql_operation', original)
        lines = refs(REPAIRED, 12, 13, "FROM support.cases c\n  WHERE c.priority = 'HIGH'")
        criteria_review = {"checks": [{"key": key, "covered": True, "reason": "r", "sql_lines": lines}
                                      for key in ("population", "priority")]}
        reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(
            side_effect=lambda **kwargs: SimpleNamespace(
                output_parsed=kwargs['text_format'].model_validate(criteria_review))))))
        question = E6_QUESTION + "\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\nx\n" + json.dumps(USER_SCOPE)
        original_context = vm.build_sql_context
        vm.build_sql_context = lambda domain: 'texto'
        self.addCleanup(setattr, vm, 'build_sql_context', original_context)
        original_schema = vm.get_domain_schema
        vm.get_domain_schema = lambda domain: SCHEMA
        self.addCleanup(setattr, vm, 'get_domain_schema', original_schema)
        with contextlib.redirect_stdout(io.StringIO()):
            vm.validate_sql_semantics(reviewer, question, 'cobalto', REPAIRED, DEPENDENCY, ordering_decision=NONE)
        self.assertIs(captured['ordering_decision'], NONE)

    def test_orchestrator_runs_sql_inside_its_step_context(self):
        from verificar_aclaraciones import O
        service = O['OrchestratorService'].__new__(O['OrchestratorService'])
        seen = []
        service.sql_service = SimpleNamespace(ask=Mock(side_effect=lambda **kwargs: seen.append(
            orq.current_ordering_context()) or {'rows': []}))
        step = SimpleNamespace(step_id='step_2', domain='cobalto', query='q')

        @orq.ordering_context_scope
        def request():
            orq.remember_step_context('step_2', E6_CONTEXT)
            service._execute_sql(step, None)
        request()
        self.assertEqual(seen, [E6_CONTEXT])
        source = Path('backend/app/services/orchestrator_service.py').read_text(encoding='utf-8')
        self.assertEqual(source.count('@ordering_context_scope'), 2)
        self.assertIn('remember_step_context(step.step_id, step_context_from_state(candidate, previous, scope_id))',
                      source)


class OrderingContractTests(unittest.TestCase):
    def test_schemas_and_prompts(self):
        from backend.app.services.text_to_sql_service import OUTPUT_PLAN_PROMPT, RequestedOutputPlan
        plan_schema = json.dumps(RequestedOutputPlan.model_json_schema())
        for value in ('none_by_interpretation', 'implicit_selection', 'previous_request_output'):
            self.assertIn(value, plan_schema)
        self.assertIn("Agrupar ('por cada agente') no es\nordenar", OUTPUT_PLAN_PROMPT)
        issue_schema = json.dumps(vm.SQLOperationReview.model_json_schema())
        for value in ('"ordering"', 'unrequested_order', 'request_quote'):
            self.assertIn(value, issue_schema)
        self.assertIn('Un defecto del ORDER BY es ordering,\nno presentation', vm.OPERATION_REVIEW_PROMPT)


if __name__ == '__main__':
    unittest.main(verbosity=2)
