"""Fragmentos SQL del planificador: como máximo una corrección si faltan o no son literales.

Origen: prueba desde el frontend con referencia_r5 (trace 9ee3c1ceef5f). Ante «¿Y cuántas son en total?», el
planificador devolvió el paso sql_query con user_fragment=null; el esquema lo admite (str | None) y nada lo corregía, de
modo que la preparación SQL fallaba con «Falta un fragmento literal de la solicitud SQL».

Ahora, para un plan ready sin aclaración pendiente, el planificador valida cada fragmento SQL con la misma validación de
la preparación (normalize_user_fragment) y, si alguno falta o no es literal, hace UNA corrección que solo pide y solo
aplica user_fragment de esos pasos: los pasos, sus herramientas, consultas y dependencias no cambian. Un fragmento
corregido que no es literal no se aplica. El backend nunca asigna por sí mismo la pregunta completa. Los planes válidos
no añaden llamadas; la ruta de aclaraciones no cambia.

Encadena la batería anterior: ejecutar este fichero ejecuta toda la cadena.
"""
from verificar_diagnostico_ambito_salida import *  # noqa: F401,F403
import verificar_aclaraciones as aclaraciones

import contextlib
import copy
import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

FRONTEND_RUN_2 = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/integracion/prueba_frontend/ejecucion_2')
H3_RUN = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/integracion/validacion_http/salida_h2h3/registro')
FOLLOW_UP = '¿Y cuántas son en total?'
E6 = ('Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por cada agente '
      'asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar».')
TWO_SQL = '¿Cuántos casos HIGH hay en Cobalto y cuántas facturas rechazadas hay en Atlas?'


def recorded_failed_plan():
    lines = (FRONTEND_RUN_2 / 'servidor_8001_utf8.log').read_text(encoding='utf-8').splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith('[API] Solicitud recibida: ¿Y cuántas'))
    prefix = '[ORCH] Plan generado: '
    return json.loads(next(line for line in lines[start:] if line.startswith(prefix))[len(prefix):])


def recorded_h3_plan():
    calls = [json.loads(line) for line in (H3_RUN / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
    attempt = [c['attempt'] for c in calls if c['format'] == 'QueryPlan'][1]
    body = next(json.loads(line)['body'] for line in (H3_RUN / 'respuestas.jsonl').read_text(encoding='utf-8').splitlines()
                if json.loads(line)['attempt'] == attempt)
    return json.loads(next(o for o in body['output'] if o['type'] == 'message')['content'][0]['text'])


class FragmentosPlanificadorTests(unittest.TestCase):

    def setUp(self):
        import backend.app.services.planner_service as pm
        from backend.app.models.planner_models import QueryPlan
        self.pm, self.QueryPlan = pm, QueryPlan

    def correct(self, plan_data, question, reply):
        """correct_sql_fragments con un cliente simulado; reply = lista de fragmentos, None o un objeto cualquiera."""
        sent = []

        def parse(**kwargs):
            sent.append(copy.deepcopy(kwargs))
            if reply is None or isinstance(reply, (list, tuple)):
                value = None if reply is None else self.pm.SQLFragmentCorrection(
                    fragments=[self.pm.SQLFragmentItem(step_id=s, user_fragment=f) for s, f in reply])
            else:
                value = reply
            return SimpleNamespace(output_parsed=value)
        plan = self.QueryPlan.model_validate(copy.deepcopy(plan_data))
        before = plan.model_dump()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            result = self.pm.correct_sql_fragments(SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'mock',
                                                   plan, question, 'SYSTEM', 'USER')
        log = [json.loads(line.split('] ', 1)[1]) for line in out.getvalue().splitlines()
               if line.startswith('[PLANNER SQL FRAGMENT CORRECTION] ')]
        return result, before, sent, log

    def assert_only_fragments_changed(self, before, after, step_ids):
        """La corrección conserva los pasos y sus dependencias: solo cambia user_fragment de los pasos indicados."""
        self.assertEqual(len(before['steps']), len(after['steps']))
        for old, new in zip(before['steps'], after['steps']):
            keep = {k: v for k, v in old.items() if not (k == 'user_fragment' and old['step_id'] in step_ids)}
            self.assertEqual(keep, {k: new[k] for k in keep}, old['step_id'])
        self.assertEqual({k: v for k, v in before.items() if k != 'steps'},
                         {k: v for k, v in after.items() if k != 'steps'})

    def prepare(self, plan, question):
        """Preparación SQL real del orquestador; se detiene al llegar al intérprete."""
        import backend.app.services.analysis_state_service as asm
        import backend.app.services.orchestrator_service as om
        reached = []

        def parse(**kwargs):
            reached.append(kwargs['text_format'].__name__)
            raise RuntimeError('intérprete alcanzado')
        orchestrator = om.OrchestratorService.__new__(om.OrchestratorService)
        orchestrator.analysis_state_service = asm.AnalysisStateService(
            SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'mock')
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                orchestrator._prepare_sql_steps(question, plan, {'turns': []}, {'atlas': {'sql': {'configured': True}}})
            except RuntimeError:
                pass
        return reached, plan.steps[0].preparation_error

    # ------------------------------------------------------------ fallo grabado

    def test_recorded_failure_valid_correction_reaches_the_interpreter(self):
        failed = recorded_failed_plan()
        self.assertIsNone(failed['steps'][0]['user_fragment'])
        result, before, sent, log = self.correct(failed, FOLLOW_UP, [('step_1', FOLLOW_UP)])
        self.assertEqual([k['text_format'].__name__ for k in sent], ['SQLFragmentCorrection'])  # una única corrección
        instruction = sent[0]['input'][-1]
        self.assertEqual(instruction['role'], 'developer')
        self.assertIn('step_1 (sql_query, dominio atlas): user_fragment ausente', instruction['content'])
        self.assertIn('No copies resolved_question, query ni el historial', instruction['content'])
        self.assertEqual(sent[0]['input'][2]['content'], self.QueryPlan.model_validate(failed).model_dump_json())
        self.assertEqual(result.steps[0].user_fragment, FOLLOW_UP)
        self.assert_only_fragments_changed(before, result.model_dump(), {'step_1'})
        self.assertEqual(log, [{'defects': [{'step_id': 'step_1', 'reason': 'missing'}], 'corrected': ['step_1'],
                                'rejected': [], 'ignored': []}])
        reached, error = self.prepare(result, FOLLOW_UP)
        self.assertEqual(reached, ['AnalysisChange'])
        self.assertIsNone(error)

    def test_recorded_failure_paraphrase_correction_is_rejected_and_the_step_still_fails(self):
        failed = recorded_failed_plan()
        for name, fragment in (('resolved_question', failed['resolved_question']),
                               ('query', failed['steps'][0]['query'])):
            with self.subTest(name):
                result, before, sent, log = self.correct(failed, FOLLOW_UP, [('step_1', fragment)])
                self.assertEqual(len(sent), 1)  # sin segunda corrección
                self.assertIsNone(result.steps[0].user_fragment)  # la paráfrasis no se aplica
                self.assertEqual(log[0]['rejected'], [{'step_id': 'step_1', 'reason': 'not_literal'}])
                self.assertEqual(result.model_dump(), before)
                reached, error = self.prepare(result, FOLLOW_UP)
                self.assertEqual(reached, [])
                self.assertIn('El planificador no devolvió el fragmento literal', error)

    def test_empty_or_unusable_correction_changes_nothing(self):
        failed = recorded_failed_plan()
        for reply in (None, [], [('step_1', '   ')], self.QueryPlan.model_validate(failed)):
            with self.subTest(type(reply).__name__):
                result, before, sent, log = self.correct(failed, FOLLOW_UP, reply)
                self.assertEqual(len(sent), 1)
                self.assertEqual(result.model_dump(), before)
                self.assertEqual(log[0]['rejected'], [{'step_id': 'step_1', 'reason': 'missing'}])

    # ------------------------------------------------------------ planes válidos: sin llamadas

    def test_valid_plans_make_no_extra_call(self):
        h3 = recorded_h3_plan()
        self.assertEqual(h3['steps'][0]['user_fragment'], FOLLOW_UP)
        result, before, sent, log = self.correct(h3, FOLLOW_UP, AssertionError('no debe llamar'))
        self.assertEqual(sent, [])
        self.assertEqual(log, [])
        self.assertEqual(result.model_dump(), before)
        rag_only = {'reasoning': 'x', 'status': 'ready', 'steps': [
            {'step_id': 'r1', 'tool': 'rag_search', 'domain': 'cobalto', 'query': 'SLA', 'user_fragment': None}]}
        self.assertEqual(self.correct(rag_only, E6, AssertionError('no debe llamar'))[2], [])

    # ------------------------------------------------------------ varias herramientas

    def test_rag_and_sql_only_the_sql_step_is_named_and_dependencies_are_kept(self):
        plan_data = {'reasoning': 'x', 'status': 'ready', 'steps': [
            {'step_id': 'step_1', 'tool': 'rag_search', 'domain': 'cobalto', 'query': 'SLA de Cobalto',
             'user_fragment': None},
            {'step_id': 'step_2', 'tool': 'sql_query', 'domain': 'cobalto', 'query': 'Contar casos HIGH',
             'user_fragment': None, 'depends_on': ['step_1']}]}
        fragment = '¿cuántos casos de prioridad HIGH han incumplido su SLA por cada agente asignado?'
        result, before, sent, log = self.correct(plan_data, E6, [('step_1', E6), ('step_2', fragment)])
        content = sent[0]['input'][-1]['content']
        self.assertIn('step_2 (sql_query, dominio cobalto)', content)
        self.assertNotIn('step_1 (', content)
        self.assertIsNone(result.steps[0].user_fragment)  # el paso documental conserva null
        self.assertEqual(result.steps[1].user_fragment, fragment)
        self.assertEqual(result.steps[1].depends_on, ['step_1'])
        self.assert_only_fragments_changed(before, result.model_dump(), {'step_2'})
        self.assertEqual(log[0]['ignored'], ['step_1'])

    # ------------------------------------------------------------ varios pasos SQL

    def test_two_sql_steps_only_the_defective_one_is_corrected(self):
        plan_data = {'reasoning': 'x', 'status': 'ready', 'steps': [
            {'step_id': 's1', 'tool': 'sql_query', 'domain': 'cobalto', 'query': 'Contar casos HIGH',
             'user_fragment': 'Cuántos casos HIGH hay en Cobalto'},
            {'step_id': 's2', 'tool': 'sql_query', 'domain': 'atlas', 'query': 'Contar facturas rechazadas',
             'user_fragment': 'facturas rechazadas de Atlas'}]}  # no literal
        result, before, sent, log = self.correct(plan_data, TWO_SQL, [
            ('s1', TWO_SQL), ('s2', 'cuántas facturas rechazadas hay en Atlas')])
        content = sent[0]['input'][-1]['content']
        self.assertIn('s2 (sql_query, dominio atlas): user_fragment que no es un tramo literal', content)
        self.assertNotIn('s1 (', content)
        self.assertEqual(result.steps[0].user_fragment, 'Cuántos casos HIGH hay en Cobalto')  # válido: intacto
        self.assertEqual(result.steps[1].user_fragment, 'cuántas facturas rechazadas hay en Atlas')
        self.assert_only_fragments_changed(before, result.model_dump(), {'s2'})
        self.assertEqual(log[0], {'defects': [{'step_id': 's2', 'reason': 'not_literal'}], 'corrected': ['s2'],
                                  'rejected': [], 'ignored': ['s1']})

    def test_the_backend_never_assigns_the_whole_question_itself(self):
        plan_data = {'reasoning': 'x', 'status': 'ready', 'steps': [
            {'step_id': 's1', 'tool': 'sql_query', 'domain': 'cobalto', 'user_fragment': None},
            {'step_id': 's2', 'tool': 'sql_query', 'domain': 'atlas', 'user_fragment': None}]}
        for reply in (None, [('s1', 'cuántos casos HIGH hay')]):
            with self.subTest(reply):
                result, before, sent, log = self.correct(plan_data, TWO_SQL, reply)
                fragments = [s.user_fragment for s in result.steps]
                self.assertNotIn(TWO_SQL, fragments)
                self.assertIsNone(fragments[1])  # sin respuesta para s2: queda sin fragmento y fallará
                self.assertEqual(len(sent), 1)

    # ------------------------------------------------------------ integración en plan_with_metadata

    def planner(self, replies, context):
        formats = []

        def parse(**kwargs):
            formats.append(kwargs['text_format'].__name__)
            value = replies[kwargs['text_format'].__name__]
            return SimpleNamespace(output_parsed=copy.deepcopy(value))
        service = self.pm.PlannerService.__new__(self.pm.PlannerService)
        service.client, service.model = SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'mock'
        service.get_monday_metadata_context = lambda *a, **k: {}
        with patch.object(self.pm, 'review_scope', lambda *a: ({'intent': 'new_request', 'basis': 'current_question'},
                                                               None)), \
                contextlib.redirect_stdout(io.StringIO()):
            plan, _ = service.plan_with_metadata(FOLLOW_UP, catalog={}, conversation_context=context)
        return plan, formats

    def test_plan_with_metadata_corrects_once_without_pending_clarification(self):
        failed = self.QueryPlan.model_validate(recorded_failed_plan())
        reply = self.pm.SQLFragmentCorrection(fragments=[self.pm.SQLFragmentItem(step_id='step_1',
                                                                                 user_fragment=FOLLOW_UP)])
        plan, formats = self.planner({'QueryPlan': failed, 'SQLFragmentCorrection': reply}, {'turns': []})
        self.assertEqual(formats, ['QueryPlan', 'SQLFragmentCorrection'])
        self.assertEqual(plan.steps[0].user_fragment, FOLLOW_UP)
        valid = self.QueryPlan.model_validate(recorded_h3_plan())
        _, formats = self.planner({'QueryPlan': valid}, {'turns': []})
        self.assertEqual(formats, ['QueryPlan'])  # plan válido: ninguna llamada extra

    def test_pending_clarification_keeps_its_own_treatment(self):
        from backend.app.models.planner_models import PendingClarificationPlan
        context = aclaraciones.pending()
        proposed = PendingClarificationPlan(reasoning='x', status='ready', message=None,
                                            resolved_question='Contar tareas HIGH en curso en Monday, Cobalto.',
                                            steps=[{'step_id': 's1', 'tool': 'sql_query', 'domain': 'cobalto',
                                                    'user_fragment': None}])
        plan, formats = self.planner({'PendingClarificationPlan': proposed}, context)
        self.assertEqual(formats, ['PendingClarificationPlan'])  # sin corrección de fragmentos
        self.assertIsNone(plan.steps[0].user_fragment)  # lo resuelve la ruta de aclaración del orquestador

    def test_orchestrator_message_distinguishes_missing_from_not_literal(self):
        for fragment, expected in ((None, 'El planificador no devolvió el fragmento literal'),
                                   ('facturas rechazadas de Atlas', 'Falta un fragmento literal de la solicitud SQL.')):
            with self.subTest(fragment):
                plan = self.QueryPlan.model_validate({'reasoning': 'x', 'status': 'ready', 'steps': [
                    {'step_id': 's1', 'tool': 'sql_query', 'domain': 'atlas', 'user_fragment': fragment}]})
                reached, error = self.prepare(plan, FOLLOW_UP)
                self.assertEqual(reached, [])
                self.assertIn(expected, error)


if __name__ == '__main__':
    unittest.main(verbosity=2)
