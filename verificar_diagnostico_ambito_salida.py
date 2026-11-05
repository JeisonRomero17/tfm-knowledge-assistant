"""Diagnóstico de un ámbito NO ejecutado con salidas kind=output (prueba desde el frontend, trace 176fb1838898).

El intérprete devolvió un único ámbito ejecutado (support.cases) y puso el nombre del agente como salida de un segundo
ámbito no ejecutado (support.agents). La regla de población única solo cuenta los ámbitos ejecutados y no se activó;
merge_analysis_change lo rechazó con un mensaje sin ámbito, entidad ni claves, y la única corrección recibió la
instrucción genérica «Corrige la extracción de la cita».

Ahora la única corrección recibe un diagnóstico tipado (ámbito, entidad, claves output y las dos alternativas) y una
instrucción estructural en lugar de la de citas, conservando la regla de citas literales. Sin fusión automática: el
backend no mueve claves; la respuesta corregida pasa por las mismas validaciones y revisiones.

Encadena la batería anterior: ejecutar este fichero ejecuta toda la cadena.
"""
from verificar_reglas_automaticas import *  # noqa: F401,F403
from verificar_reglas_automaticas import ReglasPoblacionUnicaPasoTests

import contextlib
import copy
import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace

FRONTEND_RUN = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/integracion/prueba_frontend/ejecucion_1_fallida')
FRONTEND_QUESTION = ('Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por '
                     'cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar».')
GENERIC_QUOTE_INSTRUCTION = 'Corrige la extracción de la cita; no cambies a clarify por este error ni inventes umbrales.'


def logged(prefix):
    lines = (FRONTEND_RUN / 'servidor_8001_utf8.log').read_text(encoding='utf-8').splitlines()
    return [json.loads(line.split(prefix, 1)[1]) for line in lines if line.startswith(prefix)]


class DiagnosticoAmbitoSalidaTests(unittest.TestCase):
    setUp_v1 = ReglasPoblacionUnicaPasoTests.setUp
    change = ReglasPoblacionUnicaPasoTests.change
    scope = ReglasPoblacionUnicaPasoTests.scope
    item = ReglasPoblacionUnicaPasoTests.item
    resolve = ReglasPoblacionUnicaPasoTests.resolve

    def setUp(self):
        self.setUp_v1()  # self.asm, self.review (revisión válida grabada), self.catalog, contexto documental de V1
        self.decisions = logged('[ANALYSIS STATE] Decisión: ')
        self.plan = logged('[ORCH] Plan generado: ')[0]

    def prepare(self, replies):
        """Flujo real del orquestador: _prepare_sql_steps → resolve → merge, con respuestas simuladas en orden."""
        import backend.app.services.orchestrator_service as om
        from backend.app.models.planner_models import QueryPlan
        sent = []

        def parse(**kwargs):
            sent.append(copy.deepcopy(kwargs))
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(replies[len(sent) - 1]))
        orchestrator = om.OrchestratorService.__new__(om.OrchestratorService)
        orchestrator.analysis_state_service = self.asm.AnalysisStateService(
            SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'gpt-5.4-mini')
        plan = QueryPlan.model_validate(copy.deepcopy(self.plan))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            state = orchestrator._prepare_sql_steps(FRONTEND_QUESTION, plan, {'turns': []}, copy.deepcopy(self.catalog))
        step = next(s for s in plan.steps if s.tool == 'sql_query')
        return state, step, sent, out.getvalue()

    def single_scope(self, drop=None):
        """Corrección válida: un único ámbito sobre support.cases con el agente como salida de esa población."""
        items = [copy.deepcopy(c) for c in self.decisions[1]['scopes'][0]['changes'] if c['key'] != drop]
        items.append(copy.deepcopy(self.decisions[1]['scopes'][1]['changes'][0]))
        return self.change([self.scope('step_1', 'support.cases', items)])

    # ------------------------------------------------------------ ejecución grabada

    def test_recorded_run_correction_names_scope_entity_keys_and_both_alternatives(self):
        state, step, sent, _ = self.prepare([self.decisions[0], self.decisions[1]])
        self.assertEqual(len(sent), 2)  # una única corrección
        correction = sent[1]['input'][-1]['content']
        diagnostic = self.asm.unexecuted_output_scope_error(
            self.asm.AnalysisChange.model_validate(self.decisions[0]))
        self.assertIn(self.asm.OUTPUT_SCOPE_MERGE_ERROR, correction)  # el error existente se conserva
        self.assertIn(diagnostic, correction)
        for fragment in ("ámbito 'step_2' (entidad support.agents), claves output: agent_name",
                         "decláralas kind=output en el ámbito ejecutado 'step_1'",
                         'elimina el ámbito no ejecutado', 'requiere otro paso SQL',
                         'no la conviertas en salida de otra población'):
            self.assertIn(fragment, correction)
        # La instrucción genérica de citas se sustituye; la orientación sobre citas literales se conserva.
        self.assertNotIn(GENERIC_QUOTE_INSTRUCTION, correction)
        self.assertIn('Corrige la estructura de ámbitos con una de las dos alternativas', correction)
        self.assertIn('Si mueves una clave, conserva su cita literal.', correction)
        self.assertIn('Cada evidence_quote debe ser una subcadena literal', correction)
        self.assertIn(self.asm.QUOTE_RULE, correction)
        self.assertNotIn('Corrige también el otro defecto', correction)
        self.assertNotIn(self.asm.SINGLE_POPULATION_ERROR, correction)  # un único ámbito ejecutado
        # La respuesta grabada repite la estructura: el paso sigue bloqueado, sin fusión automática.
        self.assertEqual(state, {'execute_scope_ids': []})
        self.assertIn(diagnostic, step.preparation_error)

    def test_recorded_first_request_is_unchanged(self):
        _, _, sent, _ = self.prepare([self.decisions[0], self.decisions[1]])
        recorded = json.loads((FRONTEND_RUN / 'entrada_interprete_1.json').read_text(encoding='utf-8'))
        self.assertEqual(sent[0]['input'], recorded)

    # ------------------------------------------------------------ corrección válida y revisiones existentes

    def test_a_valid_correction_goes_through_the_existing_review(self):
        state, step, sent, _ = self.prepare([self.decisions[0], self.single_scope(), self.review])
        self.assertIsNone(step.preparation_error)
        self.assertEqual([k['text_format'].__name__ for k in sent],
                         ['AnalysisChange', 'AnalysisChange', 'AnalysisStateReview'])
        self.assertEqual(state['execute_scope_ids'], ['step_1'])  # estado combinado de _prepare_sql_steps
        scope = state['scopes'][0]
        self.assertEqual(scope['entity'], 'support.cases')
        self.assertEqual(set(scope['criteria']), {'population', 'priority', 'sla_rule'})
        self.assertEqual(set(state['request_output']['step_1']), {'agent_name'})
        self.assertEqual(step.analysis_scope_id, 'step_1')

    def test_a_correction_that_loses_a_criterion_is_left_to_the_existing_review(self):
        rejected = {**self.review, 'valid': False,
                    'errors': ['Falta el criterio de prioridad HIGH pedido por el usuario.']}
        state, step, sent, _ = self.prepare([self.decisions[0], self.single_scope(drop='priority'), rejected])
        self.assertEqual(state, {'execute_scope_ids': []})
        self.assertEqual([k['text_format'].__name__ for k in sent],
                         ['AnalysisChange', 'AnalysisChange', 'AnalysisStateReview'])
        self.assertIn('Falta el criterio de prioridad HIGH', step.preparation_error)
        reviewed = json.loads(sent[2]['input'][-1]['content'])['candidate_analysis']
        self.assertNotIn('priority', reviewed['scopes'][0]['criteria'])

    # ------------------------------------------------------------ poblaciones independientes

    def test_independent_populations_stay_blocked_without_merging(self):
        question = '¿Cuántos casos de prioridad HIGH hay en Cobalto y cuántos agentes hay en Cobalto?'
        cases = self.scope('casos', 'support.cases', [
            self.item('population', 'Casos de Cobalto.', 'casos de prioridad HIGH hay en Cobalto'),
            self.item('priority', 'Casos de prioridad HIGH.', 'prioridad HIGH')])
        agents_as_output = self.scope('agentes', 'support.agents', [
            self.item('agent_count', 'Número de agentes de Cobalto.', 'cuántos agentes hay en Cobalto', kind='output')])
        agents = self.scope('agentes', 'support.agents', [
            self.item('population', 'Agentes de Cobalto.', 'agentes hay en Cobalto')])
        first = self.change([cases, agents_as_output], execute=['casos'])
        second = self.change([cases, agents])  # la corrección devuelve las dos poblaciones independientes
        state, error, sent, _ = self.resolve([first, second], question)
        self.assertIsNone(state)
        self.assertEqual(len(sent), 2)
        correction = sent[1]['input'][-1]['content']
        self.assertIn("ámbito 'agentes' (entidad support.agents), claves output: agent_count", correction)
        self.assertIn('requiere otro paso SQL', correction)
        self.assertIn(self.asm.SINGLE_POPULATION_ERROR, str(error))  # dos poblaciones: el paso se detiene

    # ------------------------------------------------------------ alcance del cambio

    def test_two_executed_scopes_keep_the_generic_instruction(self):
        state, error, sent, _ = self.resolve([self.changes[0], self.changes[1]])  # V1 grabada
        correction = sent[1]['input'][-1]['content']
        self.assertIn(GENERIC_QUOTE_INSTRUCTION, correction)
        self.assertNotIn('Estructura de ámbitos no válida', correction)

    def test_unexecuted_scope_without_output_and_clarify_get_no_diagnostic(self):
        keep = self.asm.AnalysisChange.model_validate(self.change([
            self.scope('step_1', 'support.cases', [self.item('population', 'Casos.', 'casos')]),
            self.scope('step_2', 'support.agents', [self.item('population', 'Agentes.', 'agente')])],
            execute=['step_1']))
        self.assertIsNone(self.asm.unexecuted_output_scope_error(keep))
        clarify = self.asm.AnalysisChange.model_validate({**self.decisions[0], 'mode': 'clarify'})
        self.assertIsNone(self.asm.unexecuted_output_scope_error(clarify))

    def test_other_defect_in_the_same_attempt_keeps_quote_guidance(self):
        bad = copy.deepcopy(self.decisions[0])
        bad['scopes'][0]['changes'][1]['evidence_quote'] = 'prioridad ALTA'  # cita no literal
        _, step, sent, _ = self.prepare([bad, bad])
        correction = sent[1]['input'][-1]['content']
        self.assertIn("ámbito 'step_2' (entidad support.agents), claves output: agent_name", correction)
        self.assertIn('Corrige también el otro defecto rechazado; si es una cita, corrige su extracción.', correction)
        self.assertNotIn(self.asm.OUTPUT_SCOPE_MERGE_ERROR + '\n', correction.split('Estructura de ámbitos')[0])
        self.assertIsNotNone(step.preparation_error)

    def test_merge_error_text_is_the_one_the_backend_raises(self):
        change = self.asm.AnalysisChange.model_validate(self.decisions[0])
        with self.assertRaises(ValueError) as raised:
            self.asm.merge_analysis_change(None, change, FRONTEND_QUESTION, copy.deepcopy(self.catalog))
        self.assertEqual(str(raised.exception), self.asm.OUTPUT_SCOPE_MERGE_ERROR)


if __name__ == '__main__':
    unittest.main(verbosity=2)
