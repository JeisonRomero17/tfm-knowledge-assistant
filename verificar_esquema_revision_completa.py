"""Regresión: contexto textual hacia revisión de operación con esquema estructurado."""
from verificar_aplicabilidad_previa import *
from verificar_aplicabilidad_documental import vm, DOC, GOOD, SCOPE_RULE, SCHEMA_RULE, op_review
from soporte_citas_sql import sql_refs, request_refs, request_sql, with_sql_refs, FOREIGN_CANDIDATE
from soporte_citas_sql import validating, with_unit_classification  # revisión 16 (M16)

class SchemaBoundaryTests(unittest.TestCase):
    def semantic_client(self):
        def parse(**kwargs):
            fmt=kwargs['text_format']
            # Citas SQL como referencias a líneas del candidato recibido (soporte_citas_sql).
            if fmt.__name__ == 'SQLOperationReview':  # revisión 18: formato de la operación
                data=op_review(sql=request_sql(kwargs)).model_dump()
            else:
                data=with_sql_refs({'checks':[{'key':key,'covered':True,'sql_fragments':['FROM ops.records'],
                                 'reason':'Población y criterio verificados.'}
                                for key in SCOPE_RULE['criteria']]},request_sql(kwargs))
            return SimpleNamespace(output_parsed=validating(fmt, kwargs).model_validate(data))
        return SimpleNamespace(model='mock',client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse))))
    def test_full_sql_with_real_text_context_reaches_both_reviews(self):
        generator=self.semantic_client()
        question='Cuenta los registros.'+MARKER+json.dumps(SCOPE_RULE)
        with patch.object(vm,'build_sql_context',return_value='Esquema autorizado en texto.'),patch.object(vm,'get_domain_schema',return_value=SCHEMA_RULE) as lookup:
            vm.validate_sql_semantics(generator,question,'test',GOOD,None)
        lookup.assert_called_once_with('test')
        self.assertEqual(generator.client.responses.parse.call_count,2)
        payload=json.loads(generator.client.responses.parse.call_args.kwargs['input'][-1]['content'])
        self.assertEqual(payload['schema'],SCHEMA_RULE)
    def test_structured_schema_context_preserves_existing_caller_contract(self):
        generator=self.semantic_client()
        with patch.object(vm,'build_sql_context',return_value=SCHEMA_RULE),patch.object(vm,'get_domain_schema') as lookup:
            vm.validate_sql_semantics(generator,'Cuenta.'+MARKER+json.dumps(SCOPE_RULE),'test',GOOD,None)
        lookup.assert_not_called()
        self.assertEqual(generator.client.responses.parse.call_count,2)
    def test_schema_resolution_failure_blocks_operation_and_execution(self):
        generator=self.semantic_client()
        with patch.object(vm,'build_sql_context',return_value='Texto'),patch.object(vm,'get_domain_schema',side_effect=ValueError('Esquema no disponible')):
            with self.assertRaisesRegex(ValueError,'Esquema no disponible'):
                vm.validate_sql_semantics(generator,'Cuenta.'+MARKER+json.dumps(SCOPE_RULE),'test',GOOD,None)
        self.assertEqual(generator.client.responses.parse.call_count,1)

if __name__=='__main__':unittest.main(verbosity=2)
