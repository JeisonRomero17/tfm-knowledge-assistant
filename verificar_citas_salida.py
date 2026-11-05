"""E6, revisión 14 (C1 y C2): citas de instrucciones de salida.

Ejecución real d05d7ef08825: la cita de una instrucción de salida unía
fragmentos con ';' y el único intento de corrección no sabía qué cita había
fallado. C1: el rechazo identifica key, kind y cita rechazada. C2: una
instrucción en varias partes se cita con su tramo continuo real o con una key
por parte. La validación literal y el máximo de dos intentos no cambian.

Recorrido real con el intérprete y el revisor simulados:
OrchestratorService._prepare_sql_steps → AnalysisStateService.resolve →
bind_analysis_criteria → build_sql_request_payload / build_sql_messages.
"""
from verificar_autorizacion_tablas import *  # noqa: F401,F403

import copy
import json
import unittest
from unittest.mock import patch

from verificar_aclaraciones import O, plan
from verificar_salida_peticion import NORMALIZE, service as interpreter_service
from backend.app.services.analysis_state_service import (
    AnalysisChange, QUOTE_RULE, STATE_SYSTEM_PROMPT, bind_analysis_criteria, build_documentary_context,
    normalize_evidence_quote,
)
from backend.app.services.text_to_sql_service import build_sql_messages, build_sql_request_payload

SLA_QUESTION = ("Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por "
                "cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como "
                "«Sin asignar».")
SID = 'scope_cobalto_cases_high_sla_breach_by_agent'
COBALTO = {'cobalto': {'sql': {'configured': True}}}
GROUPING = 'por cada agente asignado'
NAME = 'Muestra el nombre del agente'
LABEL = 'incluye los casos sin agente como «Sin asignar»'
CONTINUOUS = 'por cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar»'


def change(key, statement, quote, kind='membership', origin='user'):
    return {'action': 'set', 'key': key, 'statement': statement, 'origin': origin, 'evidence_quote': quote,
            'kind': kind}


def membership(population='casos de prioridad HIGH han incumplido su SLA por cada agente asignado',
               priority='casos de prioridad HIGH'):
    return [change('population', 'Casos de soporte de Cobalto.', population),
            change('priority', 'Casos con prioridad HIGH.', priority),
            change('sla_rule', 'Casos que han incumplido su SLA documentado de Cobalto.', 'han incumplido su SLA',
                   origin='documentation')]


def decision(outputs, **quotes):
    return AnalysisChange.model_validate({'mode': 'new', 'message': None, 'execute_scope_ids': [SID], 'scopes': [{
        'scope_id': SID, 'domain': 'cobalto', 'entity': 'support.cases',
        'changes': membership(**quotes) + outputs}]})


ASSIGNMENT = 'Casos por agente asignado, incluyendo los casos sin agente como «Sin asignar».'
# Decisiones registradas en d05d7ef08825.
RECORDED_ORIGINAL = decision(
    [change('agent_assignment', ASSIGNMENT, 'por cada agente asignado; Muestra el nombre del agente e incluye '
            'los casos sin agente como «Sin asignar»', kind='output')],
    population='¿cuántos casos de prioridad HIGH han incumplido su SLA por cada agente asignado?')
RECORDED_CORRECTION = decision(
    [change('agent_assignment', ASSIGNMENT, 'por cada agente asignado; incluye los casos sin agente como '
            '«Sin asignar»', kind='output')], priority='prioridad HIGH')
CONTINUOUS_CORRECTION = decision([change('agent_assignment', ASSIGNMENT, CONTINUOUS, kind='output')])
SEPARATE_OUTPUTS = [
    change('agent_grouping', 'Agrupar por agente asignado.', GROUPING, kind='output'),
    change('agent_name', 'Mostrar el nombre del agente.', NAME, kind='output'),
    change('unassigned_label', 'Incluir los casos sin agente con la etiqueta «Sin asignar».', LABEL, kind='output'),
]
SEPARATE_CORRECTION = decision(SEPARATE_OUTPUTS)


def run(decisions):
    """Prepara el paso SQL con el recorrido real del orquestador."""
    proposed = plan(steps=[
        {'step_id': 'doc', 'tool': 'rag_search', 'domain': 'cobalto', 'query': 'SLA documentado de Cobalto'},
        {'step_id': 'sql', 'tool': 'sql_query', 'domain': 'cobalto', 'user_fragment': SLA_QUESTION,
         'depends_on': ['doc']}])
    obj = O['OrchestratorService'].__new__(O['OrchestratorService'])
    obj.analysis_state_service, calls = interpreter_service(list(decisions))
    with patch.dict(O, {'normalize_user_fragment': NORMALIZE, 'build_documentary_context': build_documentary_context,
                        'bind_analysis_criteria': bind_analysis_criteria}), \
            contextlib.redirect_stdout(io.StringIO()):
        state = obj._prepare_sql_steps(SLA_QUESTION, proposed, {'turns': []}, COBALTO)
    interpreter = [call for call in calls if call['text_format'] is AnalysisChange]
    return state, proposed.steps[1], interpreter


def correction_message(interpreter_calls):
    return interpreter_calls[1]['input'][-1]['content']


class RecordedQuoteFailureTests(unittest.TestCase):
    """Reproducción de d05d7ef08825 con C1: mismo rechazo, mensaje específico."""

    def test_recorded_attempts_are_still_rejected_with_a_specific_message(self):
        # Una tercera decisión disponible no se consume: máximo dos intentos.
        state, step, calls = run([RECORDED_ORIGINAL, RECORDED_CORRECTION, CONTINUOUS_CORRECTION])
        self.assertEqual(len(calls), 2)
        self.assertEqual(state.get('execute_scope_ids'), [])
        self.assertIn('La key «agent_assignment» (kind=output) cita «por cada agente asignado; incluye los casos sin '
                      'agente como «Sin asignar»»', step.preparation_error)
        message = correction_message(calls)
        rejected = message.split('El backend rechazó el cambio:', 1)[1].split('La pregunta ACTUAL', 1)[0]
        self.assertIn('La key «agent_assignment» (kind=output) cita «por cada agente asignado; Muestra el nombre del '
                      'agente e incluye los casos sin agente como «Sin asignar»»', rejected)
        for accepted in ('population', 'priority', 'sla_rule'):
            self.assertNotIn(f'«{accepted}»', rejected)
        self.assertIn('Conserva sin cambios las citas que no se rechazaron.', rejected)
        self.assertIn(QUOTE_RULE, message)

    def test_concatenations_and_punctuation_changes_stay_rejected(self):
        for quote in ('por cada agente asignado; Muestra el nombre del agente e incluye los casos sin agente como '
                      '«Sin asignar»',
                      'por cada agente asignado; incluye los casos sin agente como «Sin asignar»',
                      'por cada agente asignado. Muestra el nombre del agente',
                      'por cada agente asignado incluye los casos sin agente',
                      'Muestra el nombre del agente; incluye los casos sin agente como «Sin asignar»'):
            with self.subTest(quote=quote), self.assertRaises(ValueError) as raised:
                normalize_evidence_quote(quote, SLA_QUESTION, 'agent_assignment', 'output')
            self.assertIn(f'La key «agent_assignment» (kind=output) cita «{quote}»', str(raised.exception))

    def test_continuous_spans_are_literal(self):
        for quote in (CONTINUOUS, GROUPING, NAME, LABEL):
            with self.subTest(quote=quote):
                self.assertEqual(normalize_evidence_quote(quote, SLA_QUESTION, 'k', 'output'), quote)

    def test_message_without_key_keeps_its_previous_contract(self):
        with self.assertRaisesRegex(ValueError, r'^Un criterio no tiene una cita literal válida en la pregunta '
                                                r'actual\. Corrige la cita'):
            normalize_evidence_quote('texto inexistente', SLA_QUESTION)

    def test_quote_rule_reaches_the_interpreter(self):
        self.assertIn("evidence_quote es un único fragmento continuo de current_question", STATE_SYSTEM_PROMPT)
        self.assertIn('declara una key por parte, del mismo kind', STATE_SYSTEM_PROMPT)


def output_of(state):
    return state['request_output'][SID]


class OutputInstructionPreservationTests(unittest.TestCase):
    """Ninguna instrucción de salida se pierde ni se sobrescribe al preparar SQL."""

    def assert_sql_step_receives(self, step, quotes):
        self.assertIsNone(step.preparation_error)
        payload = build_sql_request_payload(step.query, 'cobalto', None, None)
        self.assertEqual(payload['current_question'], SLA_QUESTION)
        self.assertNotIn('request_output', payload['analysis_scope'])
        self.assertEqual(set(payload['analysis_scope']['criteria']), {'population', 'priority', 'sla_rule'})
        sent = json.dumps(build_sql_messages(payload), ensure_ascii=False)
        for quote in quotes:
            self.assertIn(quote, step.query)
            self.assertIn(quote, sent)

    def test_correction_with_the_continuous_span(self):
        state, step, calls = run([RECORDED_ORIGINAL, CONTINUOUS_CORRECTION])
        self.assertEqual(len(calls), 2)
        self.assertEqual(output_of(state), {'agent_assignment': {'statement': ASSIGNMENT,
                                                                 'evidence_quote': CONTINUOUS}})
        self.assert_sql_step_receives(step, [CONTINUOUS])

    def test_correction_with_one_key_per_part_keeps_all_three_instructions(self):
        state, step, calls = run([RECORDED_ORIGINAL, SEPARATE_CORRECTION])
        self.assertEqual(len(calls), 2)
        self.assertEqual(output_of(state), {
            'agent_grouping': {'statement': 'Agrupar por agente asignado.', 'evidence_quote': GROUPING},
            'agent_name': {'statement': 'Mostrar el nombre del agente.', 'evidence_quote': NAME},
            'unassigned_label': {'statement': 'Incluir los casos sin agente con la etiqueta «Sin asignar».',
                                 'evidence_quote': LABEL}})
        # Las salidas no entran en los criterios de selección.
        self.assertEqual(set(state['scopes'][0]['criteria']), {'population', 'priority', 'sla_rule'})
        self.assert_sql_step_receives(step, [GROUPING, NAME, LABEL])

    def test_first_attempt_with_separate_keys_needs_no_correction(self):
        state, step, calls = run([SEPARATE_CORRECTION])
        self.assertEqual(len(calls), 1)
        self.assertEqual(set(output_of(state)), {'agent_grouping', 'agent_name', 'unassigned_label'})
        self.assert_sql_step_receives(step, [GROUPING, NAME, LABEL])

    def test_duplicate_output_key_is_rejected_not_overwritten(self):
        duplicated = decision([change('agent_output', 'Agrupar por agente.', GROUPING, kind='output'),
                               change('agent_output', 'Etiqueta «Sin asignar».', LABEL, kind='output')])
        state, step, calls = run([duplicated, copy.deepcopy(duplicated)])
        self.assertEqual(len(calls), 2)
        self.assertIn('modificaciones duplicadas', step.preparation_error)
        self.assertEqual(state.get('execute_scope_ids'), [])

    def test_sql_step_receives_every_instruction_even_if_the_interpreter_declares_one(self):
        # El paso SQL parte de la petición literal: una instrucción no
        # declarada como salida no se pierde para la generación SQL.
        only_grouping = decision([change('agent_grouping', 'Agrupar por agente asignado.', GROUPING, kind='output')])
        state, step, _ = run([only_grouping])
        self.assertEqual(set(output_of(state)), {'agent_grouping'})
        self.assert_sql_step_receives(step, [GROUPING, NAME, LABEL])


if __name__ == '__main__':
    unittest.main(verbosity=2)
