"""Regresión acumulada: igualdad exacta de selección y presentación separadas."""
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from verificar_conservacion_seleccion import (PreviousTests, SelectionTests, MetadataTests,
    SynthesisEvidenceTests, ClarifiedSQLTests, FragmentCaseTests, SQLLimitTests,
    SelectionPreservationTests, previous, policy, change, CATALOG, resolve_with)
from backend.app.services.analysis_state_service import (
    AnalysisStateService, AnalysisChange, AnalysisStateReview, validate_selection_preservation)
from verificar_limites_sql import query, sql_service
from backend.app.models.sql_models import SQLGenerationResult

LIST_QUESTION='Muéstrame hasta 3 casos de esa misma selección, con identificador, prioridad y estado.'
REJECTION=("scope_id=cobalto.support.cases, key=selection_policy.intent, criterio incorrecto: "
           "same_selection, incompatible con la solicitud actual porque añade columnas/presentación nuevas.")


def replay(selected_policy=True):
    calls=[]
    def parse(**kwargs):
        calls.append(copy.deepcopy(kwargs))
        if kwargs['text_format'] is AnalysisChange:
            return SimpleNamespace(output_parsed=change())
        return SimpleNamespace(output_parsed=AnalysisStateReview(valid=False,errors=[REJECTION]))
    ctx={'turns':[{'analysis_state':previous()}]}
    if selected_policy:ctx['selection_policy']=policy(LIST_QUESTION)
    obj=AnalysisStateService(SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse))),'mock')
    return obj,ctx,calls


class PresentationReviewTests(unittest.TestCase):
    def test_recorded_empty_selection_preserves_high_and_negative_case_id(self):
        obj,ctx,calls=replay()
        ctx['turns'][0]['analysis_state']['scopes'][0]['criteria']['case_id']={
            'statement':'Casos con identificador de caso -1.','origin':'user',
            'evidence_quote':'identificador de caso -1'}
        before=copy.deepcopy(ctx['turns'][0]['analysis_state']['scopes'][0]['criteria'])
        with patch('builtins.print') as diagnostic:
            result=obj.resolve(LIST_QUESTION,ctx,CATALOG)
        self.assertEqual(result['scopes'][0]['criteria'],before)
        self.assertEqual(len(calls),1)
        self.assertTrue(any('exact_selection_preservation' in str(call) for call in diagnostic.call_args_list))

    def test_recorded_false_rejection_cannot_reopen_presentation_when_selection_is_identical(self):
        obj,ctx,calls=replay();before=copy.deepcopy(ctx)
        state=obj.resolve(LIST_QUESTION,ctx,CATALOG)
        self.assertEqual(state['scopes'][0]['criteria'],previous()['scopes'][0]['criteria'])
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0]['text_format'],AnalysisChange)
        self.assertEqual(ctx,before)

    def test_no_policy_still_uses_semantic_review_even_with_identical_selection(self):
        obj,ctx,calls=replay(False)
        with self.assertRaisesRegex(ValueError,'Revisión del alcance'):
            obj.resolve(LIST_QUESTION,ctx,CATALOG)
        self.assertEqual(sum(c['text_format'] is AnalysisStateReview for c in calls),2)

    def test_changed_selection_never_receives_deterministic_approval(self):
        obj,ctx,calls=resolve_with([change('remove'),change('remove')])
        with self.assertRaises(ValueError):obj.resolve(ctx['selection_policy']['question'],ctx,CATALOG)
        self.assertEqual(sum(c['text_format'] is AnalysisStateReview for c in calls),0)

    def test_preservation_check_returns_explicit_proof_only_for_bound_identical_selection(self):
        before=previous();candidate=copy.deepcopy(before)
        self.assertIs(validate_selection_preservation(before,candidate,policy(LIST_QUESTION),LIST_QUESTION),True)
        self.assertIs(validate_selection_preservation(before,candidate,None,LIST_QUESTION),False)

    def test_new_columns_limit_or_order_do_not_require_selection_repair(self):
        for question in (LIST_QUESTION,'Cuenta esa misma selección.',
                         'Muestra identificador de esa misma selección.',
                         'Lista hasta 1 de esa misma selección, ordenada por identificador.'):
            with self.subTest(question=question):
                obj,ctx,calls=replay();ctx['selection_policy']['question']=question
                state=obj.resolve(question,ctx,CATALOG)
                self.assertEqual(state['scopes'][0]['criteria'],previous()['scopes'][0]['criteria'])
                self.assertEqual(len(calls),1)

    def test_explicit_filter_change_still_calls_semantic_reviewer(self):
        question='Quita el filtro de prioridad.'
        proposal=change('remove','priority');proposal.scopes[0].changes[0].evidence_quote=question
        obj,ctx,calls=resolve_with([proposal],False,question)
        result=obj.resolve(question,ctx,CATALOG)
        self.assertNotIn('priority',result['scopes'][0]['criteria'])
        self.assertEqual(sum(c['text_format'] is AnalysisStateReview for c in calls),1)

    def test_invalid_presentation_still_blocked_before_database(self):
        for limit in (None,6):
            with self.subTest(limit=limit):
                generation=SQLGenerationResult(answerable=True,structured_query=query(limit=limit),
                    sql='',tables_used=[],explanation='Listado')
                obj,execute,review=sql_service(generation,ValueError('Límite incorrecto para la operación.'))
                with self.assertRaisesRegex(ValueError,'Límite incorrecto'):
                    obj._execute_checked(generation,'Muestra 3 casos.','cobalto',None)
                review.assert_called_once();execute.assert_not_called()

    def test_modified_origin_or_quote_is_not_treated_as_exact_preservation(self):
        for key,value in (('origin','documentation'),('evidence_quote','otra cita')):
            with self.subTest(key=key):
                candidate=previous();candidate['scopes'][0]['criteria']['priority'][key]=value
                with self.assertRaises(ValueError):
                    validate_selection_preservation(previous(),candidate,policy(LIST_QUESTION),LIST_QUESTION)


if __name__=='__main__':unittest.main(verbosity=2)
