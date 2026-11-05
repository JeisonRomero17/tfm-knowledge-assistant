"""Cobertura documental de fórmulas completas y regresión acumulada.

Revisión 17: formula_checks (cuatro aspectos con su propia evaluación) se
sustituye por la decisión obligatoria de cada unidad del texto
(documentary_rule_checks.units). Cada prueba conserva su garantía con el
contrato nuevo; la equivalencia se indica en cada una.
"""
from verificar_revision_documental_coherente import *
from verificar_aplicabilidad_documental import vm, generator, op_review, validate, DOC, GOOD
from soporte_citas_sql import sql_refs
import sqlite3


def units_of(data):
    """Decisiones de las unidades del único fragmento de DOC."""
    return data['documentary_rule_checks'][0]['units']['fragment_1']


class FormulaCoverageTests(unittest.TestCase):
    def mutated(self, mutate):
        return op_review().with_mutation(mutate)

    @unittest.skip("ARCHIVADA (revisión 18): comprobaciones documentales duplicadas u omitidas: imposibles con el formato cerrado por regla; sustituta: ReglasCheckFormatTests")
    def test_missing_duplicate_or_partial_aspects_block_approval(self):
        # Antes: aspectos ausentes o repetidos. Ahora: comprobación documental
        # ausente o repetida; las unidades parciales son imposibles por esquema.
        def remove(data):
            data['documentary_rule_checks'] = []

        def duplicate(data):
            data['documentary_rule_checks'] = data['documentary_rule_checks'] * 2
        for name, mutate in {'ausente': remove, 'repetida': duplicate}.items():
            with self.subTest(name), self.assertRaisesRegex(ValueError, 'revisión exacta'):
                validate(self.mutated(mutate))

        def partial(data):
            del units_of(data)['u3']
        with self.assertRaises(Exception):
            validate(self.mutated(partial))

    def test_rejected_default_blocks_even_when_global_flags_are_true(self):
        # Antes: default_behavior rechazado. Ahora: unidad not_implemented, con su texto exacto.
        def reject(data):
            units_of(data)['u3'] = {'status': 'not_implemented', 'evidence_ids': [],
                                   'reason': 'La alternativa residual amplía una condición documentada.'}
        # Revisión 17 (opción 2): el fixture no cita código examinado; bloquea igual, como
        # revisión no concluyente.
        with self.assertRaisesRegex(ValueError, 'Negación documental sin evidencia SQL verificable para rule: «B tiene '
                                                'objetivo 20.»'):
            validate(self.mutated(reject))

    def test_each_aspect_requires_literal_documents_and_sql(self):
        # Antes: cada aspecto exigía citas documentales y SQL literales. Ahora: el
        # texto es el de la unidad (exacto por construcción) y una unidad
        # implemented exige evidencia que resuelva en el candidato.
        invented = [vm.SQLLineRef(**sql_refs(GOOD, 'SQL inventado')[0]).model_dump()]

        def no_ids(data):
            units_of(data)['u2']['evidence_ids'] = []

        def unknown_id(data):
            units_of(data)['u2']['evidence_ids'] = ['e99']

        # Revisión 18: la evidencia es de cada regla; la mutación hace que la regla cite esa evidencia.
        def invented_sql(data):
            data['documentary_rule_checks'][0]['evidence'][0]['sql_lines'] = invented
            units_of(data)['u2']['evidence_ids'] = [data['documentary_rule_checks'][0]['evidence'][0]['evidence_id']]

        def no_lines(data):
            data['documentary_rule_checks'][0]['evidence'][0]['sql_lines'] = []
            units_of(data)['u2']['evidence_ids'] = [data['documentary_rule_checks'][0]['evidence'][0]['evidence_id']]
        for name, (mutate, message) in {
            'sin evidencia': (no_ids, 'implementada sin evidencia verificable'),
            'evidencia desconocida': (unknown_id, 'implementada sin evidencia verificable'),
            # Revisión 18: la evidencia es de cada regla; la no resoluble deja la regla sin evidencia verificable.
            'SQL inventado': (invented_sql, 'implementada sin evidencia verificable'),
            'evidencia sin líneas': (no_lines, 'implementada sin evidencia verificable'),
        }.items():
            with self.subTest(name), self.assertRaisesRegex(ValueError, message):
                validate(self.mutated(mutate))

    def test_not_applicable_is_not_an_evidence_bypass(self):
        # not_applicable sin motivo bloquea, y no acredita nada: si ninguna unidad
        # queda implementada, la regla documental no está acreditada.
        def without_reason(data):
            units_of(data)['u2'] = {'status': 'not_applicable', 'evidence_ids': [], 'reason': ''}

        def all_not_applicable(data):
            for name in units_of(data):
                units_of(data)[name] = {'status': 'not_applicable', 'evidence_ids': [], 'reason': 'No aplica.'}
        with self.assertRaisesRegex(ValueError, 'no aplicable sin motivo'):
            validate(self.mutated(without_reason))
        with self.assertRaisesRegex(ValueError, 'Ningún texto documental acreditado como implementado'):
            validate(self.mutated(all_not_applicable))

    def test_verified_general_formula_remains_accepted(self):
        validate(op_review())

    @unittest.skip("ARCHIVADA (revisión 18): esquema por unidad de fragmento (UnitsFragment) retirado; sustituta: ReglasCheckFormatTests")
    def test_formula_checks_are_required_in_strict_sdk_contract(self):
        # Antes: formula_checks obligatorio. Ahora: una decisión obligatoria por unidad.
        from openai.lib._pydantic import to_strict_json_schema
        gen = validate(op_review())
        schema = to_strict_json_schema(gen.client.responses.parse.call_args.kwargs['text_format'])
        self.assertNotIn('formula_checks', json.dumps(schema))
        units = schema['$defs']['UnitsFragment1']
        self.assertEqual(units['required'], ['u1', 'u2', 'u3'])

    def test_generic_default_changes_results_for_unknown_and_null_categories(self):
        db=sqlite3.connect(':memory:');db.execute('CREATE TABLE records (kind TEXT, amount INTEGER)')
        db.executemany('INSERT INTO records VALUES (?,?)',[('X',8),('Y',8),('Z',8),(None,8)])
        broad="SELECT COUNT(*) FROM records WHERE CASE WHEN kind='X' THEN amount ELSE amount+1 END > 7"
        explicit="SELECT COUNT(*) FROM records WHERE CASE WHEN kind='X' THEN amount WHEN kind='Y' THEN amount+1 ELSE NULL END > 7"
        self.assertEqual(db.execute(broad).fetchone()[0],4)
        self.assertEqual(db.execute(explicit).fetchone()[0],2);db.close()

    def test_invalid_and_missing_inputs_do_not_gain_a_fallback_value(self):
        db=sqlite3.connect(':memory:');db.execute('CREATE TABLE records (start_value INTEGER, end_value INTEGER)')
        db.executemany('INSERT INTO records VALUES (?,?)',[(1,9),(None,9),(9,None),(9,1)])
        safe='SELECT COUNT(*) FROM records WHERE CASE WHEN end_value >= start_value THEN end_value-start_value ELSE NULL END > 4'
        fallback='SELECT COUNT(*) FROM records WHERE COALESCE(ABS(end_value-start_value),99) > 4'
        self.assertEqual(db.execute(safe).fetchone()[0],1)
        self.assertEqual(db.execute(fallback).fetchone()[0],4);db.close()

    def test_formula_rejection_prevents_database_execution(self):
        # Una unidad not_implemented impide ejecutar el SQL.
        result=gm.SQLGenerationResult(answerable=True,structured_query=None,sql=GOOD,tables_used=['ops.records'],explanation='fixture')
        object.__setattr__(result,'_requires_full_sql',True)
        obj=sm.SQLService.__new__(sm.SQLService)

        def reject(data):
            units_of(data)['u2'] = {'status': 'not_implemented', 'evidence_ids': [], 'reason': 'Cobertura incorrecta'}
        obj.text_to_sql=generator(self.mutated(reject))
        with patch.object(sm,'validate_sql'),patch.object(vm,'build_sql_context',return_value='Texto'),patch.object(vm,'get_domain_schema',return_value=SCHEMA_RULE),patch.object(sm,'execute_read_only_sql') as execute:
            with patch.object(sm,'validate_sql_semantics',side_effect=lambda **kw:vm.validate_sql_operation(obj.text_to_sql,'Cuenta.',SCOPE_RULE,SCHEMA_RULE,kw['sql'],[],'test')):
                # Revisión 17 (opción 2): sin código examinado, revisión no concluyente; no se ejecuta.
                with self.assertRaisesRegex(ValueError,'Negación documental sin evidencia SQL verificable para rule: «A tiene objetivo 5;»'):
                    obj._execute_checked(result,'Cuenta.'+MARKER+json.dumps(SCOPE_RULE),'test',None)
        execute.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
