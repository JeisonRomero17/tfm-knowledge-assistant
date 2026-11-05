"""Formato por criterio: impedir modos sin candidatos vigentes que los respalden."""
from verificar_esquema_revision_completa import *

class PredicateContractTests(unittest.TestCase):
    def capture(self,scope):
        parse=Mock(return_value=SimpleNamespace(output_parsed=None))
        client=SimpleNamespace(responses=SimpleNamespace(parse=parse))
        with self.assertRaises(ValueError):
            gm.review_documentary_predicates(client,'mock',{'analysis_scope':scope},SCHEMA_RULE)
        return parse.call_args.kwargs['text_format']
    def item(self,key='rule',mode='row_dependent',selection=None):
        return {'key':key,'mode':mode,'document_quotes':[DOC],'applicability_columns':['ops.records.band'],
                'selection_criterion_keys':selection or [],'reason':'fixture'}
    def test_no_selection_mode_without_independent_criteria(self):
        fmt=self.capture(SCOPE_RULE)
        with self.assertRaises(Exception):fmt.model_validate({'reviews':[self.item(mode='selection')]})
        fmt.model_validate({'reviews':[self.item()]})
    def test_selection_still_available_for_real_active_filter(self):
        scope=copy.deepcopy(SCOPE_RULE);scope['criteria']['band']={'origin':'user','statement':'Una banda.'}
        fmt=self.capture(scope)
        fmt.model_validate({'reviews':[self.item(mode='selection',selection=['band'])]})
        for key in ['population','removed','rule']:
            with self.subTest(key=key),self.assertRaises(Exception):
                fmt.model_validate({'reviews':[self.item(mode='selection',selection=[key])]})
    def test_each_documentary_criterion_has_its_own_key_contract(self):
        scope=copy.deepcopy(SCOPE_RULE);scope['criteria']['other_rule']={'origin':'documentation','statement':'Otra regla.'}
        fmt=self.capture(scope)
        fmt.model_validate({'reviews':[self.item(),self.item('other_rule')]})
        with self.assertRaises(Exception):
            fmt.model_validate({'reviews':[self.item(selection=['rule'])]})
    def test_strict_sdk_schema_for_multiple_criteria(self):
        from openai.lib._pydantic import to_strict_json_schema
        scope=copy.deepcopy(SCOPE_RULE);scope['criteria']['other_rule']={'origin':'documentation','statement':'Otra regla.'}
        schema=to_strict_json_schema(self.capture(scope))
        self.assertIn('reviews',schema['required'])

if __name__=='__main__':unittest.main(verbosity=2)
