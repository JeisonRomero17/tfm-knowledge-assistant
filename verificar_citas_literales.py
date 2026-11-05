"""Regresión acumulada: criterio común de cita literal con políticas explícitas (R2).

Cada comprobación de cita literal del backend usaba su propio criterio:
- unas toleraban espacios y mayúsculas, otras ni espacios;
- unas retiraban comillas envolventes y otras no;
- ninguna impedía que una cifra se citara dentro de un número mayor
  ("4 horas" dentro de "24 horas").

literal_quote_service fija una lógica común y tres políticas:
- USER_TEXT: texto del usuario;
- DOCUMENT: evidencia documental;
- MODEL_TEXT: texto del modelo.
Las citas SQL mantienen su comparación por lexemas exactos.

Real: el módulo común y cada comprobación del backend. Simulado: respuestas
LLM donde la comprobación las recibe.
"""
from verificar_concepto_propuesto import *
import verificar_salida_peticion as salida
from backend.app.services.literal_quote_service import DOCUMENT, MODEL_TEXT, USER_TEXT, find_literal, is_literal
from backend.app.services.orchestrator_service import normalize_user_fragment
from backend.app.services.analysis_state_service import normalize_evidence_quote, bind_analysis_criteria
from backend.app.services.conversation_scope_review_service import _literal_quote
from backend.app.services.conversation_clarification_service import FreeTextClarificationReview, review_free_text_clarification
from backend.app.services.structured_sql_service import has_documentary_quote, validate_derived_constant
from backend.app.services.text_to_sql_service import plan_requested_output
from backend.app.services.sql_semantic_validator_service import sql_fragment_matches

SOURCE = 'Muéstrame los casos con prioridad alta abiertos\nhace más de 24 horas, por favor.'
ACCEPT = [  # (cita, motivo): diferencias de presentación
    ('prioridad alta', 'exacta'),
    ('prioridad   alta abiertos hace', 'espacios y salto de línea'),
    ('Prioridad Alta', 'mayúsculas'),
    ('"prioridad alta"', 'comillas envolventes'),
    ('«prioridad alta»', 'comillas angulares'),
    ('más de 24 horas', 'cifra completa'),
]
REJECT = [  # (cita, motivo): paráfrasis o cambio de valor
    ('prioridad baja', 'otra palabra'),
    ('alta prioridad', 'orden'),
    ('priorídad alta', 'acento'),
    ('prioridad-alta', 'puntuación'),
    ('4 horas', 'cifra dentro de un número mayor'),
    ('más de 2', 'número truncado'),
    ('casos urgentes', 'paráfrasis'),
    ('', 'vacía'),
]


def check_a1(quote, source):
    try:
        return normalize_user_fragment(quote, source) is not None
    except ValueError:
        return False


def check_a2(quote, source):
    try:
        return normalize_evidence_quote(quote, source) is not None
    except ValueError:
        return False


def check_a4(quote, source):
    return _literal_quote(quote, source)


def check_a5(quote, source):
    review = FreeTextClarificationReview(status='complete', evidence_quotes=[quote], reason='ok')
    client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=review))))
    with contextlib.redirect_stdout(io.StringIO()):
        return review_free_text_clarification(client, 'mock', source, {}, SimpleNamespace(model_dump=lambda **k: {})) is not None


def check_a6(quote, source):
    generation = gen('Respuesta.', [], [op(quote, [], False)])
    return not SynthesisService._generation_issues(source, generation, {}, {})['invalid_quotes']


def check_a7(quote, source):
    def parse(**kwargs):
        return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate({
            'operation': 'list', 'count_target': 'rows', 'unsupported_features': [], 'explanation': 'x',
            'fields': [{'request_quote': quote, 'columns': ['public.invoices.status'], 'resolved': True,
                        'derivation': 'none'}]}))
    client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            plan_requested_output(client, 'mock', {'current_question': source}, salida.ATLAS_SCHEMA)
        return True
    except ValueError:
        return False


USER_TEXT_CHECKS = {
    'A1 fragmento SQL (orquestador)': check_a1,
    'A2 cita de criterio (estado de análisis)': check_a2,
    'A4 revisión de alcance': check_a4,
    'A5 aclaración libre': check_a5,
    'A6 operación de síntesis': check_a6,
    'A7 campo de salida SQL': check_a7,
}


class PolicyTests(unittest.TestCase):
    """Lógica común: presentación tolerada, contenido intacto."""

    def test_user_text_accepts_presentation_and_rejects_paraphrase(self):
        for quote, reason in ACCEPT:
            with self.subTest(accept=reason):
                self.assertTrue(is_literal(quote, SOURCE, USER_TEXT))
        for quote, reason in REJECT:
            with self.subTest(reject=reason):
                self.assertFalse(is_literal(quote, SOURCE, USER_TEXT))

    def test_kept_value_is_the_exact_source_span(self):
        self.assertEqual(find_literal('PRIORIDAD   ALTA', SOURCE, USER_TEXT), 'prioridad alta')
        self.assertEqual(find_literal('alta abiertos hace', SOURCE, USER_TEXT), 'alta abiertos\nhace')
        self.assertEqual(find_literal('¿Cuántos casos hay?', 'Dime: cuántos casos hay en total', USER_TEXT), 'cuántos casos hay')

    def test_ambiguous_case_is_not_chosen(self):
        source = 'El SLA y el sla del anexo'
        self.assertIsNone(find_literal('Sla', source, USER_TEXT))
        self.assertTrue(is_literal('Sla', source, USER_TEXT))
        self.assertEqual(find_literal('SLA', source, USER_TEXT), 'SLA')  # coincidencia exacta primero

    def test_numeric_boundaries(self):
        for quote, source, expected in [
            ('4 horas', 'en 4 horas', True), ('4 horas', 'en 24 horas', False),
            ('1.5', 'factor 1.5 aplicado', True), ('1.5', 'factor 1.50', False), ('1.5', 'factor 11.5', False),
            ('5', 'nivel 5, luego', True), ('5', 'nivel 5,5', False), ('P1', 'prioridad P1', True),
        ]:
            with self.subTest(quote=quote, source=source):
                self.assertEqual(is_literal(quote, source, USER_TEXT), expected)

    def test_document_policy_keeps_case_and_decodes_presentation(self):
        texts = ['Prioridad P1:\n  objetivo de 4 horas.']
        self.assertTrue(is_literal('Prioridad P1: objetivo de 4 horas.', texts, DOCUMENT))
        self.assertTrue(is_literal('"Prioridad P1:\\n objetivo"', texts, DOCUMENT))
        self.assertFalse(is_literal('prioridad p1', texts, DOCUMENT))
        self.assertFalse(is_literal('objetivo de 24 horas', ['objetivo de 4 horas'], DOCUMENT))
        self.assertFalse(is_literal('4 horas', ['objetivo de 24 horas'], DOCUMENT))

    def test_model_text_policy_only_tolerates_whitespace(self):
        body = 'Se recuperaron 5 de\n 12 registros.'
        self.assertTrue(is_literal('recuperaron 5 de 12', body, MODEL_TEXT))
        self.assertFalse(is_literal('Recuperaron 5 de 12', body, MODEL_TEXT))
        self.assertFalse(is_literal('"recuperaron 5 de 12"', body, MODEL_TEXT))


class UserTextConsistencyTests(unittest.TestCase):
    """Todas las comprobaciones de texto del usuario deciden igual."""

    def test_same_decision_in_every_check(self):
        for name, check in USER_TEXT_CHECKS.items():
            for quote, reason in ACCEPT:
                with self.subTest(check=name, accept=reason):
                    self.assertTrue(check(quote, SOURCE))
            for quote, reason in REJECT:
                with self.subTest(check=name, reject=reason):
                    self.assertFalse(check(quote, SOURCE))

    def test_value_bearing_checks_keep_the_source_span(self):
        self.assertEqual(normalize_user_fragment('Prioridad  ALTA', SOURCE), 'prioridad alta')
        self.assertEqual(normalize_evidence_quote('"Prioridad  ALTA"', SOURCE), 'prioridad alta')

    def test_output_quote_reaches_the_step_query(self):
        state, _, _ = salida.first_listing()
        for query, expected in [
            ('Muéstrame las 3 facturas de Atlas con la fecha de emisión más reciente.', True),
            ('Muéstrame LAS 3 FACTURAS de Atlas con la fecha de\nemisión más reciente.', True),
            ('Muéstrame las tres facturas de Atlas más recientes.', False),
            ('Muéstrame las 13 facturas de Atlas con la fecha de emisión más reciente.', False),
        ]:
            step = {'step_id': 'sql', 'tool': 'sql_query', 'domain': 'atlas',
                    'analysis_scope_id': 'invoices', 'query': query}
            with self.subTest(query=query):
                if expected:
                    bind_analysis_criteria(salida.plan(steps=[step]), copy.deepcopy(state))
                else:
                    with self.assertRaises(ValueError):
                        bind_analysis_criteria(salida.plan(steps=[step]), copy.deepcopy(state))

    def test_derived_constant_quote(self):
        columns = {'total_amount': {'type': 'numeric'}}
        criterion = {'statement': 'Facturas con importe  negativo.', 'origin': 'user'}
        for quote, expected in [('importe negativo', True), ('Importe NEGATIVO', True),
                                ('importe menor que cero', False), ('negativos', False)]:
            condition = {'kind': 'column', 'column': 'total_amount', 'operator': 'lt', 'values': ['0'],
                         'value_source': 'derived', 'derivation': {'meaning': 'negative', 'expression_quote': quote}}
            with self.subTest(quote=quote):
                if expected:
                    validate_derived_constant('k', condition, criterion, columns)
                else:
                    with self.assertRaises(ValueError):
                        validate_derived_constant('k', condition, criterion, columns)


class OtherPoliciesTests(unittest.TestCase):
    """Las políticas distintas se conservan donde el contexto lo exige."""

    def test_documentary_quotes(self):
        texts = ['Objetivo: 4 horas para prioridad P1.']
        self.assertTrue(has_documentary_quote('"Objetivo:  4 horas"', texts))
        self.assertFalse(has_documentary_quote('objetivo: 4 horas', texts))
        self.assertFalse(has_documentary_quote('4 horas', ['Objetivo: 24 horas.']))

    def test_sql_fragments_keep_exact_lexemes(self):
        sql = "SELECT * FROM t WHERE status = 'Closed' AND \"Name\" = 'x'"
        self.assertTrue(sql_fragment_matches("status   =   'Closed'", sql))
        self.assertFalse(sql_fragment_matches("status = 'closed'", sql))
        self.assertFalse(sql_fragment_matches('"name" = \'x\'', sql))

    def test_retrieval_reviewer_quotes_stay_case_sensitive(self):
        from backend.app.models.synthesis_models import RetrievalAssertionReview
        body = 'Se muestran 5 registros.'
        for quote, accepted in [('muestran  5 registros', True), ('Muestran 5 registros', False)]:
            review = RetrievalAssertionReview(assertions=[{'quote': quote, 'kind': 'retrieved_count'}])
            service = SynthesisService.__new__(SynthesisService)
            service.client = Mock(responses=Mock(parse=Mock(return_value=SimpleNamespace(output_parsed=review))))
            with self.subTest(quote=quote), contextlib.redirect_stdout(io.StringIO()):
                if accepted:
                    self.assertEqual(len(service._review_retrieval_assertions(body, 1)), 1)
                else:
                    with self.assertRaises(SynthesisEvidenceError):
                        service._review_retrieval_assertions(body, 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
