"""Regresión acumulada: revisión previa de predicados documentales (E6, revisión 9).

Validación real de la revisión 8 (trace 7bce64a8f44d): falló antes de generar
SQL, en sql.predicate_review. El candidato registrado declaró sla_rule como
`universal` con applicability_columns (priority, created_at, closed_at,
status) y selection_criterion_keys=[priority]. La comprobación determinista
"Una regla universal no puede declarar dependencias de selección" lo rechazó
(correctamente), la excepción salió de generate() sin diagnóstico y el
orquestador la convirtió en tool_execution_error genérico.

Contrato (sin cambios de significado):
- la revisión previa solo clasifica el valor/objetivo documental: el objetivo
  de 8 horas depende de la prioridad, fijada por el criterio vigente
  `priority` → selection con selection_criterion_keys=[priority];
- la fórmula de medición, que cambia por estado en cada registro (CLOSED →
  closed_at; OPEN/IN_PROGRESS → instante actual), no se representa aquí: la
  conservan el SQL (ramas explícitas), la barrera estructural y las
  formula_checks de la revisión de operación. Cambiar universal por selection
  no la acredita;
- created_at, closed_at y status son columnas de medición, no de
  aplicabilidad.

Causa general: el formato estructurado de la revisión previa permitía al
modelo expresar combinaciones que el backend rechaza después (universal con
dependencias), mientras que la revisión de operación ya restringía cada modo.
Corrección: el mismo contrato por modo en la revisión previa, descripciones
de campo que separan objetivo y medición, y diagnóstico interno del rechazo.
No se relaja ninguna comprobación ni se añaden llamadas.

Real: review_documentary_predicates, TextToSQLService.generate,
OrchestratorService._execute_step_safely. Simulado: respuestas LLM.
"""
from verificar_evidencia_revisor_sla import *
import logging
from pydantic import BaseModel
from backend.app.services import text_to_sql_service as gm_text
from backend.app.services.structured_sql_service import evidence_texts, has_documentary_quote

# Evidencia documental literal del log (step_1).
RULE_TEXT_LOG = (
    "El SLA mide el tiempo transcurrido desde la creación del caso hasta su cierre, en horas corridas.\n"
    "Para casos abiertos ( OPEN o IN_PROGRESS ), el tiempo transcurrido se calcula desde la fecha de creación "
    "hasta la fecha y hora actual de la consulta.\n"
    "Para casos cerrados ( CLOSED ), se calcula desde la fecha de creación hasta la fecha de cierre.\n"
    "Un caso incumple el SLA cuando el tiempo transcurrido es estrictamente mayor al SLA objetivo de su prioridad. "
    "Si ambos tiempos son iguales, todavía no existe incumplimiento.\n"
    "La fecha de última actualización registra cambios en el caso. No detiene ni reinicia el plazo del SLA y no "
    "debe utilizarse como sustituto de la fecha de cierre ni del momento actual.\n"
    "Si faltan las fechas necesarias o son inconsistentes, no puede determinarse el cumplimiento del SLA de ese caso.\n"
    "El SLA objetivo aplicable a cada prioridad corresponde a la tabla de niveles de servicio de esta página.\n"
    "Los casos que superan el tiempo objetivo deben identificarse como casos con SLA vencido para facilitar su "
    "seguimiento.")
LEVELS_TEXT_LOG = (
    "Niveles de servicio\nCobalto utiliza niveles de servicio para establecer el tiempo objetivo de atención de "
    "las solicitudes.\nEl SLA depende de la prioridad asignada al caso.\nPrioridad: CRITICAL\nSLA objetivo: 2 horas\n"
    "Prioridad: HIGH\nSLA objetivo: 8 horas\nPrioridad: MEDIUM\nSLA objetivo: 24 horas\nPrioridad: LOW\n"
    "SLA objetivo: 48 horas\nLos casos de prioridad CRITICAL deben recibir atención prioritaria y tienen un SLA "
    "objetivo de 2 horas.")
DEPENDENCY_LOG = json.dumps([{'step_id': 'step_1', 'tool': 'rag_search', 'status': 'success',
                              'result': [{'text': RULE_TEXT_LOG}, {'text': LEVELS_TEXT_LOG}]}], ensure_ascii=False)
SCOPE_LOG = {'scope_id': 'cobalto_cases_priority_high_sla_breach_by_assigned_agent', 'domain': 'cobalto',
             'entity': 'support.cases', 'criteria': {
                 'population': {'statement': 'Casos de soporte de Cobalto.', 'origin': 'user',
                                'evidence_quote': 'casos de prioridad HIGH'},
                 'priority': {'statement': 'Casos con prioridad HIGH.', 'origin': 'user',
                              'evidence_quote': 'de prioridad HIGH'},
                 'sla_rule': {'statement': 'Casos que han incumplido su SLA según la regla documentada de Cobalto.',
                              'origin': 'documentation', 'evidence_quote': 'han incumplido su SLA'}}}
# Candidato exacto de [SQL PREDICATE REVIEW CANDIDATE].
CANDIDATE_LOG = {
    'key': 'sla_rule', 'mode': 'universal',
    'document_quotes': ['Un caso incumple el SLA cuando el tiempo transcurrido es estrictamente mayor al SLA '
                        'objetivo de su prioridad.',
                        'El SLA objetivo aplicable a cada prioridad corresponde a la tabla de niveles de servicio '
                        'de esta página.',
                        'Prioridad: HIGH', 'SLA objetivo: 8 horas'],
    'applicability_columns': ['support.cases.priority', 'support.cases.created_at', 'support.cases.closed_at',
                              'support.cases.status'],
    'selection_criterion_keys': ['priority'],
    'reason': 'La documentación define una regla general e independiente de atributos para determinar el '
              'incumplimiento del SLA: comparar el tiempo transcurrido con el objetivo de la prioridad; además '
              'fija el objetivo para HIGH. La evaluación depende de columnas de caso para calcular el tiempo '
              '(creación/cierre/estado), pero la regla en sí no selecciona un único objetivo variable por fila más '
              'allá de la prioridad ya explícita en el criterio documental.'}
VALID_SELECTION = {**CANDIDATE_LOG, 'mode': 'selection', 'applicability_columns': [],
                   'reason': 'La prioridad HIGH, fijada por el criterio vigente, determina el único objetivo.'}


class FreeReview(BaseModel):
    """Salida libre (sin el contrato por modo), para reproducir el candidato."""
    reviews: list[gm_text.DocumentaryPredicateReview]


def predicate_client(item, free=False):
    def parse(**kwargs):
        if free:
            return SimpleNamespace(output_parsed=FreeReview(reviews=[item]))
        return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate({'reviews': [item]}))
    return SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))


def review_log(item, free=False):
    output = io.StringIO()
    payload = {'analysis_scope': SCOPE_LOG, 'dependency_context': DEPENDENCY_LOG}
    with contextlib.redirect_stdout(output):
        try:
            result = gm_text.review_documentary_predicates(predicate_client(item, free), 'mock', payload,
                                                           SLA_AGENT_SCHEMA)
        except ValueError as error:
            result = error
    return result, output.getvalue()


def rejected_line(log):
    line = next(line for line in log.splitlines() if line.startswith('[SQL PREDICATE REVIEW REJECTED]'))
    return json.loads(line.split(' ', 4)[4])


class RecordedCandidateTests(unittest.TestCase):
    """El candidato registrado y la condición que lo rechaza."""

    def test_candidate_quotes_are_literal_so_only_the_mode_contract_fails(self):
        texts = evidence_texts(SCOPE_LOG, DEPENDENCY_LOG)
        self.assertTrue(all(has_documentary_quote(quote, texts) for quote in CANDIDATE_LOG['document_quotes']))

    def test_recorded_candidate_is_rejected_with_internal_diagnostic(self):
        result, log = review_log(gm_text.DocumentaryPredicateReview(**CANDIDATE_LOG), free=True)
        self.assertIsInstance(result, ValueError)
        self.assertIn('no cumple el contrato de su modo', str(result))
        diagnostic = rejected_line(log)
        self.assertEqual(diagnostic['reason'], 'La revisión previa no cumple el contrato de su modo.')
        locations = [tuple(detail['loc']) for detail in diagnostic['details']]
        self.assertIn(('reviews', '0', 'AuthorizedPredicateReview0universal', 'applicability_columns'), locations)
        self.assertIn(('reviews', '0', 'AuthorizedPredicateReview0universal', 'selection_criterion_keys'), locations)
        # Sin texto documental ni valores de registros en el diagnóstico.
        self.assertNotIn('estrictamente mayor', json.dumps(diagnostic, ensure_ascii=False))

    def test_structured_format_cannot_express_universal_with_dependencies(self):
        captured = {}

        def parse(**kwargs):
            captured['format'] = kwargs['text_format']
            return SimpleNamespace(output_parsed=None)
        client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            gm_text.review_documentary_predicates(client, 'mock', {'analysis_scope': SCOPE_LOG}, SLA_AGENT_SCHEMA)
        fmt = captured['format']
        with self.assertRaises(Exception):
            fmt.model_validate({'reviews': [CANDIDATE_LOG]})
        fmt.model_validate({'reviews': [VALID_SELECTION]})
        from openai.lib._pydantic import to_strict_json_schema
        schema = json.dumps(to_strict_json_schema(fmt), ensure_ascii=False)
        self.assertIn('No las que solo intervienen en medir o calcular', schema)

    @unittest.skip("ARCHIVADA (revisión 18): variantes de la operación con applicability_columns retiradas; sustituta: ReglasOperationContractTests")
    def test_operation_review_variants_keep_the_column_description(self):
        captured = {}

        def parse(**kwargs):
            captured['format'] = kwargs['text_format']
            return SimpleNamespace(output_parsed=None)
        reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(
            parse=Mock(side_effect=parse))))
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            vm.validate_sql_operation(reviewer, SLA_QUESTION, SCOPE_LOG, SLA_AGENT_SCHEMA, ADMITTED, [], 'cobalto')
        from openai.lib._pydantic import to_strict_json_schema
        schema = json.dumps(to_strict_json_schema(captured['format']), ensure_ascii=False)
        self.assertIn('no incluir las usadas solo para calcular la métrica', schema)


class ValidRepresentationTests(unittest.TestCase):
    """selection por la prioridad vigente continúa hasta generar SQL."""

    def test_selection_by_priority_is_accepted(self):
        for columns in ([], ['support.cases.priority']):
            with self.subTest(columns=columns):
                result, _ = review_log({**VALID_SELECTION, 'applicability_columns': columns})
                self.assertNotIsInstance(result, Exception, result)
                self.assertEqual((result[0]['mode'], result[0]['selection_criterion_keys']),
                                 ('selection', ['priority']))

    def test_generation_continues_to_full_sql_with_the_valid_representation(self):
        generator = gm.TextToSQLService.__new__(gm.TextToSQLService)
        generator.model = 'mock'

        def parse(**kwargs):
            fmt = kwargs['text_format']
            if 'reviews' in fmt.model_fields:
                data = {'reviews': [VALID_SELECTION]}
            elif issubclass(fmt, gm.RequestedOutputPlan):
                data = {'operation': 'count', 'count_target': 'rows', 'unsupported_features': ['group_by'],
                        'explanation': 'Conteo por agente con etiqueta de ausencia.', 'fields': [
                            {'request_quote': 'por cada agente asignado',
                             'columns': ['support.cases.assigned_agent_id', 'support.agents.agent_name'],
                             'resolved': True, 'derivation': 'aggregate'},
                            {'request_quote': 'incluye los casos sin agente como «Sin asignar»',
                             'columns': ['support.cases.assigned_agent_id'], 'resolved': True,
                             'derivation': 'null_label'}]}
            else:
                data = {'answerable': True, 'structured_query': None, 'sql': ADMITTED,
                        'tables_used': ['support.cases', 'support.agents'], 'explanation': 'SLA por agente'}
            return SimpleNamespace(output_parsed=fmt.model_validate(data))
        generator.client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        question = SLA_QUESTION + MARKER + json.dumps(SCOPE_LOG, ensure_ascii=False)
        with patch.object(gm, 'build_sql_context', return_value='fixture'), \
             patch.object(gm, 'get_domain_schema', return_value=SLA_AGENT_SCHEMA), \
             contextlib.redirect_stdout(io.StringIO()):
            result = generator.generate(question, 'cobalto', DEPENDENCY_LOG)
        self.assertTrue(result.answerable)
        self.assertEqual(result.sql, ADMITTED)
        self.assertEqual(generator.client.responses.parse.call_count, 3)
        payload = json.loads(generator.client.responses.parse.call_args.kwargs['input'][-1]['content'])
        self.assertEqual(payload['generation_mode'], 'sql')
        self.assertEqual(payload['documentary_predicate_reviews'][0]['mode'], 'selection')
        # La selección no exime de la fórmula por estado: la barrera sigue
        # rechazando un ELSE que extienda la fórmula de los abiertos.
        self.assertIsNotNone(barrier_message(CAND_2))
        self.assertIsNone(barrier_message(ADMITTED))


class ApplicabilityRejectionsKeptTests(unittest.TestCase):
    """Se conservan los rechazos de aplicabilidad no acreditada."""

    def test_inconsistent_or_unaccredited_reviews_are_rejected(self):
        cases = {
            'universal_con_columnas': {**VALID_SELECTION, 'mode': 'universal', 'selection_criterion_keys': [],
                                       'applicability_columns': ['support.cases.priority']},
            'universal_con_seleccion': {**VALID_SELECTION, 'mode': 'universal'},
            'selection_sin_criterio': {**VALID_SELECTION, 'selection_criterion_keys': []},
            'selection_con_population': {**VALID_SELECTION, 'selection_criterion_keys': ['population']},
            'selection_con_la_propia_regla': {**VALID_SELECTION, 'selection_criterion_keys': ['sla_rule']},
            'row_dependent_sin_columnas': {**VALID_SELECTION, 'mode': 'row_dependent', 'selection_criterion_keys': []},
            'row_dependent_con_seleccion': {**VALID_SELECTION, 'mode': 'row_dependent',
                                            'applicability_columns': ['support.cases.priority']},
            'unavailable_con_columnas': {**VALID_SELECTION, 'mode': 'unavailable', 'selection_criterion_keys': [],
                                         'applicability_columns': ['support.cases.priority']},
            'columna_no_autorizada': {**VALID_SELECTION, 'applicability_columns': ['support.cases.secret']},
            'cita_no_literal': {**VALID_SELECTION, 'document_quotes': ['El SLA de HIGH es 8 horas.']},
        }
        for name, item in cases.items():
            with self.subTest(name):
                result, log = review_log(item)
                self.assertIsInstance(result, Exception)
                if name == 'cita_no_literal':
                    self.assertIn('citas documentales literales', str(result))
                    self.assertEqual(rejected_line(log)['key'], 'sla_rule')

    def test_unavailable_without_evidence_stops_before_sql(self):
        result, _ = review_log({**VALID_SELECTION, 'mode': 'unavailable', 'selection_criterion_keys': [],
                                'document_quotes': []})
        self.assertEqual(result[0]['mode'], 'unavailable')


class StepErrorDiagnosticTests(unittest.TestCase):
    """La causa no se pierde al clasificarla como tool_execution_error."""

    def test_step_error_logs_class_and_type_without_message(self):
        from backend.app.services import orchestrator_service as orchestrator
        obj = orchestrator.OrchestratorService.__new__(orchestrator.OrchestratorService)
        obj._execute_step = Mock(side_effect=ValueError('La revisión previa no cumple el contrato de su modo.'))
        step = SimpleNamespace(step_id='step_2', tool='sql_query', domain='cobalto', preparation_error=None)
        with self.assertLogs(orchestrator.logger, level='WARNING') as logs:
            result = obj._execute_step_safely(step, None)
        self.assertEqual(result['error']['type'], 'tool_execution_error')
        line = next(record for record in logs.output if '[ORCH STEP ERROR]' in record)
        self.assertIn('step=step_2 tool=sql_query error_class=ValueError type=tool_execution_error', line)
        self.assertNotIn('contrato de su modo', line)


if __name__ == '__main__':
    unittest.main(verbosity=2)
