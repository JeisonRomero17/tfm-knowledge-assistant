"""Barrera de residuos CASE: pruebas estructurales sin interpretación del modelo."""
from verificar_cobertura_formulas import *
from backend.app.services.sql_semantic_validator_service import assert_documentary_case_residuals as guard

class StructuralCaseTests(unittest.TestCase):
    def test_recorded_nested_residual_is_rejected(self):
        sql="""SELECT c.priority,COUNT(*) FROM support.cases c WHERE
        CASE c.priority WHEN 'HIGH' THEN CASE WHEN c.status='CLOSED'
        THEN EXTRACT(EPOCH FROM(c.closed_at-c.created_at))/3600.0
        ELSE EXTRACT(EPOCH FROM(CURRENT_TIMESTAMP-c.created_at))/3600.0 END > 8
        END GROUP BY c.priority"""
        with self.assertRaisesRegex(ValueError,'Cobertura estructural'):guard(sql)
    def test_explicit_branches_and_indeterminate_residual_are_accepted(self):
        guard("SELECT COUNT(*) FROM records WHERE CASE WHEN kind='X' THEN amount WHEN kind='Y' THEN amount+1 ELSE NULL END > 7")
        guard("SELECT COUNT(*) FROM records WHERE CASE kind WHEN 'X' THEN amount WHEN 'Y' THEN amount+1 END > 7")
    def test_false_residual_for_boolean_filter_is_accepted(self):
        guard("SELECT COUNT(*) FROM records WHERE CASE WHEN kind='X' THEN amount>7 ELSE FALSE END")
    def test_unreachable_default_proved_by_same_qualified_column(self):
        guard("SELECT CASE WHEN r.kind='X' THEN amount WHEN r.kind='Y' THEN amount+1 ELSE 99 END FROM records r WHERE r.kind IN ('X','Y')")
        guard("SELECT CASE r.kind WHEN 'X' THEN amount ELSE 99 END FROM records r WHERE (r.kind='X') AND amount>7")
    def test_unknown_or_null_residual_without_filter_is_rejected(self):
        for default in ['99','CURRENT_TIMESTAMP','amount+1','COALESCE(amount,99)']:
            with self.subTest(default=default),self.assertRaises(ValueError):
                guard("SELECT CASE WHEN kind='X' THEN amount ELSE "+default+" END FROM records")
    def test_other_column_alias_or_incomplete_coverage_cannot_prove_unreachable(self):
        for where in ["r.other='X'","s.kind='X'","kind='X'","r.kind IN ('X','Y')","r.kind IS NULL"]:
            with self.subTest(where=where),self.assertRaises(ValueError):
                guard("SELECT CASE WHEN r.kind='X' THEN amount ELSE 99 END FROM records r WHERE "+where)
    def test_or_not_join_cte_and_subquery_are_not_used_as_proof(self):
        cases=["SELECT CASE WHEN kind='X' THEN amount ELSE 99 END FROM records WHERE kind='X' OR amount>7",
               "SELECT CASE WHEN kind='X' THEN amount ELSE 99 END FROM records WHERE NOT kind='Y'",
               "WITH t AS (SELECT * FROM records) SELECT CASE WHEN kind='X' THEN amount ELSE 99 END FROM t WHERE kind='X'",
               "SELECT CASE WHEN r.kind='X' THEN amount ELSE 99 END FROM records r JOIN other s ON r.id=s.id WHERE r.kind='X'",
               "SELECT CASE WHEN kind='X' THEN amount ELSE 99 END FROM records WHERE kind IN (SELECT kind FROM other)"]
        for sql in cases:
            with self.subTest(sql=sql),self.assertRaises(ValueError):guard(sql)
    def test_comments_and_literals_do_not_create_conditional_nodes(self):
        guard("SELECT 'CASE WHEN x THEN y ELSE z END', $$CASE ELSE END$$ FROM records /* CASE ELSE END */")
        guard("SELECT CASE WHEN kind='ELSE' THEN amount ELSE /* comment */ NULL END FROM records")
    def test_nested_residual_checked_even_when_outer_default_is_neutral(self):
        with self.assertRaises(ValueError):
            guard("SELECT CASE WHEN kind='X' THEN CASE WHEN flag='Y' THEN amount ELSE amount+1 END ELSE NULL END FROM records")
    def test_parenthesized_neutral_and_quoted_identifiers(self):
        guard('SELECT CASE WHEN "kind"=\'X\' THEN amount ELSE ((NULL)) END FROM records')
        guard('SELECT CASE WHEN "kind"=\'X\' THEN amount ELSE 99 END FROM records WHERE "kind"=\'X\'')
    def test_malformed_or_excessive_sql_fails_closed(self):
        for sql in ["SELECT CASE WHEN kind='X' THEN amount ELSE 99", "SELECT 'unterminated", 'SELECT '+('CASE WHEN 1=1 THEN '*65)+'1'+(' END'*65)]:
            with self.subTest(sql=sql[:50]),self.assertRaises(ValueError):guard(sql)
    def test_union_of_explicit_when_values_and_conjunctive_filter(self):
        guard("SELECT CASE WHEN kind IN ('X','Y') THEN amount ELSE 99 END FROM records WHERE kind IN ('X','Y','Z') AND kind IN ('X','Y')")
        with self.assertRaises(ValueError):
            guard("SELECT CASE WHEN kind='X' AND flag='Y' THEN amount ELSE 99 END FROM records WHERE kind='X'")
    def test_affirmative_model_cannot_override_residual_guard(self):
        sql="SELECT COUNT(*) FROM ops.records WHERE CASE WHEN band='A' THEN elapsed ELSE elapsed+1 END > 5"
        obj=generator(op_review())
        with self.assertRaisesRegex(ValueError,'Cobertura estructural'):
            vm.validate_sql_operation(obj,'Cuenta.',SCOPE_RULE,SCHEMA_RULE,sql,[],'test')
        obj.client.responses.parse.assert_not_called()
    def test_real_review_chain_blocks_before_database_even_with_affirmative_semantic_review(self):
        sql="SELECT COUNT(*) FROM ops.records WHERE CASE WHEN band='A' THEN elapsed ELSE elapsed+1 END > 5"
        generation=gm.SQLGenerationResult(answerable=True,sql=sql,structured_query=None,tables_used=['ops.records'],explanation='fixture')
        object.__setattr__(generation,'_requires_full_sql',True)
        def parse(**kwargs):
            # Citas SQL como referencias a líneas del candidato recibido (soporte_citas_sql).
            data=with_sql_refs({'checks':[{'key':key,'covered':True,'sql_fragments':['FROM ops.records'],'reason':'Afirmación insuficiente'} for key in SCOPE_RULE['criteria']]},request_sql(kwargs))
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data))
        obj=sm.SQLService.__new__(sm.SQLService);obj.text_to_sql=SimpleNamespace(model='mock',client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse))))
        with patch.object(sm,'validate_sql'),patch.object(vm,'build_sql_context',return_value='Texto'),patch.object(vm,'get_domain_schema',return_value=SCHEMA_RULE),patch.object(sm,'execute_read_only_sql') as db:
            with self.assertRaisesRegex(ValueError,'Cobertura estructural'):
                obj._execute_checked(generation,'Cuenta.'+MARKER+json.dumps(SCOPE_RULE),'test',None)
        db.assert_not_called()
        self.assertEqual(obj.text_to_sql.client.responses.parse.call_count,1)

if __name__=='__main__':unittest.main(verbosity=2)
