"""Regresión acumulada de retirada idempotente y pruebas documentales verificables."""
from verificar_aplicabilidad_documental import *
from verificar_retiro_filtro_explicito import scope_context,decision,scope_client,check
from backend.app.services.conversation_scope_review_service import ScopeReview

class AbsentFilterTests(unittest.TestCase):
    def absent(self,**updates):
        data=decision().model_dump()
        data.update(filter_instruction='remove',filter_target_status='already_absent',
            filter_target_keys=['priority'],filter_absence_confirmed=True,message=None,options=[])
        data.update(updates)
        return ScopeReview.model_validate(data)
    def test_absent_filter_continues_with_unchanged_remaining_criteria(self):
        ctx=scope_context(extra=True);del ctx['active_analysis']['scopes'][0]['criteria']['priority']
        before=copy.deepcopy(ctx)
        client=scope_client(self.absent());facts,blocked=check(client,ctx)
        self.assertIsNone(blocked)
        self.assertEqual(facts['validated_filter_target']['criterion_keys'],[])
        self.assertEqual(facts['validated_filter_target']['already_absent_keys'],['priority'])
        self.assertEqual(ctx,before)
    def test_absence_without_confirmation_does_not_authorize(self):
        ctx=scope_context();ctx['active_analysis']['scopes'][0]['criteria']={}
        client=scope_client(self.absent(filter_absence_confirmed=False),self.absent(filter_absence_confirmed=False))
        _,blocked=check(client,ctx);self.assertIsNotNone(blocked)
    def test_present_key_cannot_be_claimed_absent(self):
        client=scope_client(self.absent(),self.absent())
        _,blocked=check(client,scope_context());self.assertIsNotNone(blocked)
    def test_failed_unique_review_can_correct_to_already_absent(self):
        ctx=scope_context();ctx['active_analysis']['scopes'][0]['criteria']={}
        client=scope_client(decision(),self.absent())
        _,blocked=check(client,ctx);self.assertIsNone(blocked)
        self.assertEqual(client.responses.parse.call_count,2)
    def test_ambiguous_multiple_scopes_cannot_authorize_absence(self):
        ctx=scope_context();ctx['active_analysis']['scopes'].append(copy.deepcopy(ctx['active_analysis']['scopes'][0]))
        client=scope_client(self.absent(),self.absent())
        _,blocked=check(client,ctx);self.assertIsNotNone(blocked)

class DocumentaryProofTests(unittest.TestCase):
    """Pruebas documentales verificables. Revisión 17: con el contrato por unidad la
    evidencia SQL es la de evidence (resuelta en el candidato) y el texto es el de
    cada unidad; la aplicabilidad declarada se comprueba contra el SQL actual."""
    def proof(self,sql=None,decisions=None,**updates):
        """Revisión con evidencia explícita: el SQL indicado entero (referencia a sus
        líneas) y una decisión explícita por unidad (por defecto, implemented)."""
        def mutate(data):
            item=data['documentary_rule_checks'][0];item.update(updates)
            if sql is not None:
                item['evidence']=[{'evidence_id':'e1','sql_lines':sql_refs(sql,sql)}]
                for name in item['units']['fragment_1']:
                    status,reason=(decisions or {}).get(name,('implemented','Aplicada en el SQL.'))
                    item['units']['fragment_1'][name]={'status':status,'reason':reason,
                        'evidence_ids':['e1'] if status=='implemented' else []}
        return op_review().with_mutation(mutate)
    def test_recorded_affirmative_without_proof_is_rejected(self):
        # Afirmación sin prueba: ninguna unidad implementada con evidencia.
        def affirm(data):
            item=data['documentary_rule_checks'][0];item['evidence']=[]
            for name in item['units']['fragment_1']:
                item['units']['fragment_1'][name]={'status':'non_condition','evidence_ids':[],'reason':''}
        with self.assertRaisesRegex(ValueError,'Ningún texto documental acreditado como implementado'):
            validate(op_review().with_mutation(affirm),BAD)
    @unittest.skip("ARCHIVADA (revisión 18): columna de aplicabilidad declarada por la operación (sin revisión de predicados) retirada; sustituta: ReglasPriorApplicabilityTests")
    def test_claimed_governing_column_absent_in_sql_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'Columna de aplicabilidad'):
            validate(self.proof(BAD),BAD)
    def test_invented_sql_fragment_cannot_prove_dependency(self):
        # Evidencia citada de otro candidato (GOOD) para el SQL revisado (BAD).
        # Revisión 18 (M17 + M18): el aspecto verificado con SQL no verificable deja las reglas indeterminadas.
        with self.assertRaisesRegex(ValueError,'evidencia SQL no verificable'):
            validate(self.proof(),BAD)
    @unittest.skip("ARCHIVADA (revisión 18): columna de aplicabilidad declarada por la operación retirada; sustituta: ReglasPriorApplicabilityTests")
    def test_column_name_in_literal_is_not_a_column_reference(self):
        sql="SELECT COUNT(*) FROM ops.records WHERE 'band'='band' AND elapsed>5;"
        with self.assertRaisesRegex(ValueError,'Columna de aplicabilidad'):
            validate(self.proof(sql),sql)
    def test_fabricated_document_quote_is_rejected(self):
        # No hay citas de texto libre: el revisor decide unidades numeradas y el texto
        # lo reconstruye el backend. El contrato no tiene ningún campo de cita.
        from openai.lib._pydantic import to_strict_json_schema
        gen=validate(op_review())
        schema=json.dumps(to_strict_json_schema(gen.client.responses.parse.call_args.kwargs['text_format']))
        for field in ('document_quotes','document_refs','document_quote'):
            self.assertNotIn(f'"{field}"',schema)
    @unittest.skip("ARCHIVADA (revisión 18): selección declarada por la operación retirada; sustituta: ReglasPriorApplicabilityTests")
    def test_selection_proof_cannot_use_removed_criterion(self):
        # La clave no existe en los criterios vigentes: la rechaza el esquema o el backend.
        with self.assertRaisesRegex(ValueError,'por selección|selection_criterion_keys|validation error'):
            validate(self.proof(mode='selection',selection_criterion_keys=['band_filter'],applicability_columns=[]))
    def test_valid_single_category_proof_uses_current_selection(self):
        scope=copy.deepcopy(SCOPE_RULE);scope['criteria']['band_filter']={'statement':'Banda A.','origin':'user'}
        sql="SELECT COUNT(*) FROM ops.records WHERE band='A' AND elapsed>5;"
        validate(self.proof(sql,decisions={'u3':('not_applicable','La selección es la banda A.')},
                            mode='selection',selection_criterion_keys=['band_filter'],applicability_columns=[]),
                 sql,scope)
    def test_valid_row_dependent_proof_is_accepted(self):
        validate(op_review(),GOOD)

if __name__=='__main__':unittest.main(verbosity=2)
