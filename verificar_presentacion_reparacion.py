"""Regresión acumulada: coherencia de la presentación entre generación,
validación y reparación explícita (E6, revisión 3).

Inconsistencias que se demuestran aquí:
- I1: la barrera acepta la etiqueta con residuo identidad, y COALESCE nunca la
  activa; pero la reparación explícita rechazaba cualquier CASE o COALESCE de
  la plantilla. Una consulta que necesita reparar su fórmula documental no
  podía conservar su expresión de presentación.
- I2: la barrera rechaza `CASE … ELSE 24`, pero aceptaba
  `COALESCE(CASE … END, 24)`, que asigna el mismo valor a las categorías
  residuales. La reparación ya lo prohibía.

Simulado: respuestas LLM (generación inicial, reparación, revisor de
criterios y de operación), validate_sql estructural y PostgreSQL. Real:
SQLService.ask, TextToSQLService.repair, compile_explicit_case_repair, la
barrera estructural, validate_sql_semantics y validate_sql_operation.
"""
from verificar_etiquetas_salida import *
from backend.app.services import text_to_sql_service as ts
from backend.app.services.explicit_case_repair_service import compile_explicit_case_repair

PREDICATE_REVIEWS = [{'key': 'rule', 'mode': 'row_dependent', 'applicability_columns': ['ops.records.band'],
                      'selection_criterion_keys': [], 'reason': 'El objetivo depende de la banda.'}]
FAILED_SQL = ("SELECT r.id, CASE WHEN r.owner IS NULL THEN 'Sin asignar' ELSE r.owner END AS responsable "
              "FROM ops.records r WHERE r.elapsed > CASE WHEN r.band = 'A' THEN 5 WHEN r.band = 'B' THEN 20 ELSE 24 END")
LABEL_CASE = "CASE WHEN r.owner IS NULL THEN 'Sin asignar' ELSE r.owner END AS responsable"
LABEL_COALESCE = "COALESCE(r.owner, 'Sin asignar') AS responsable"
BRANCHES = [{'condition_sql': "r.band = 'A'", 'result_sql': '5'}, {'condition_sql': "r.band = 'B'", 'result_sql': '20'}]
COMPILED_THRESHOLD = "r.elapsed > (CASE WHEN (r.band = 'A') THEN (5) WHEN (r.band = 'B') THEN (20) ELSE NULL END)"


def template(label=LABEL_CASE, where='r.elapsed > __formula_0__', tail=''):
    return f"SELECT r.id, {label} FROM ops.records r WHERE {where}{tail}"


def explicit(sql_template, branches=None):
    return SimpleNamespace(answerable=True, structured_query=None, sql='', tables_used=['ops.records'],
                           explanation='Reparación', sql_template=sql_template,
                           conditional_expressions=[SimpleNamespace(expression_id=0, branches=[
                               SimpleNamespace(**branch) for branch in (branches or BRANCHES)])])


def repair_path(sql_template):
    """SQLService.ask: generación inicial inválida → reparación explícita real →
    validación completa → ejecución simulada."""
    initial = gm.SQLGenerationResult(answerable=True, sql=FAILED_SQL, structured_query=None,
                                     tables_used=['ops.records'], explanation='Listado')
    object.__setattr__(initial, '_requires_full_sql', True)
    object.__setattr__(initial, '_documentary_predicate_reviews', PREDICATE_REVIEWS)
    # Los revisores citan el SQL reparado, con la fórmula ya compilada.
    reviews = coherent_reviews(None, COMPILED_THRESHOLD).client.responses.parse.side_effect

    def parse(**kwargs):
        fmt = kwargs['text_format']
        if fmt.__name__ == 'ExplicitDocumentarySQLRepair':
            return SimpleNamespace(output_parsed=fmt.model_validate({
                'answerable': True, 'structured_query': None, 'sql': '', 'tables_used': ['ops.records'],
                'explanation': 'Objetivo por banda con residuo NULL.', 'sql_template': sql_template,
                'conditional_expressions': [{'expression_id': 0, 'branches': BRANCHES}]}))
        return reviews(**kwargs)

    text_to_sql = ts.TextToSQLService.__new__(ts.TextToSQLService)
    text_to_sql.model = 'mock'
    text_to_sql.client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
    text_to_sql.generate = Mock(return_value=initial)
    obj = sm.SQLService.__new__(sm.SQLService)
    obj.text_to_sql = text_to_sql
    question = 'Lista los registros que superan su objetivo y su responsable.' + MARKER + json.dumps(SCOPE_LABEL)
    with patch.object(sm, 'validate_sql'), patch.object(vm, 'build_sql_context', return_value='Texto'), \
         patch.object(ts, 'build_sql_context', return_value='Texto'), \
         patch.object(vm, 'get_domain_schema', return_value=SCHEMA_LABEL), \
         patch.object(sm, 'execute_read_only_sql', side_effect=lambda sql, domain: {**copy.deepcopy(ROWS), 'generated_sql': sql,
                                                    'tables_used': ['ops.records']}) as database, \
         contextlib.redirect_stdout(io.StringIO()):
        try:
            return obj.ask(question, 'test'), database
        except ValueError as error:
            return error, database


class RepairKeepsPresentationTests(unittest.TestCase):
    """I1: la reparación conserva la presentación que la validación acepta."""

    def test_repair_keeps_identity_label(self):
        result, database = repair_path(template())
        self.assertNotIsInstance(result, Exception, result)
        self.assertTrue(result['sql_repaired'])
        executed = database.call_args.kwargs['sql']
        self.assertIn("CASE WHEN r . owner IS NULL THEN 'Sin asignar' ELSE r . owner END AS responsable", executed)
        self.assertIn("ELSE NULL END", executed)
        self.assertNotIn('ELSE 24', executed)

    def test_repair_keeps_coalesce_label(self):
        result, database = repair_path(template(LABEL_COALESCE))
        self.assertNotIsInstance(result, Exception, result)
        self.assertIn("COALESCE ( r . owner , 'Sin asignar' ) AS responsable", database.call_args.kwargs['sql'])

    def test_compiled_repair_keeps_template_text(self):
        compiled = compile_explicit_case_repair(explicit(template()))
        self.assertTrue(compiled.sql.startswith("SELECT r . id , CASE WHEN r . owner IS NULL THEN 'Sin asignar' ELSE r . owner END"))


class RepairStillRestrictedTests(unittest.TestCase):
    """La reparación sigue sin admitir CASE o COALESCE libres."""

    def test_free_conditionals_in_template_are_rejected(self):
        for name, sql_template in {
            'coalesce_formula': template(where='r.elapsed > COALESCE(__formula_0__, 24)'),
            'case_en_where': template(where="r.elapsed > CASE WHEN r.band = 'C' THEN 7 ELSE NULL END AND r.elapsed > __formula_0__"),
            'etiqueta_reutilizada': template(tail=' ORDER BY responsable'),
            'etiqueta_de_regla': template("CASE WHEN r.owner IS NULL THEN 'Cola' ELSE 'Asignado' END AS destino"),
            'coalesce_con_marcador': template("COALESCE(__formula_0__, 0) AS objetivo", where='r.id > 0'),
            'coalesce_tres_argumentos': template("COALESCE(r.owner, r.band, 'x') AS responsable"),
            'coalesce_en_funcion': template("UPPER(COALESCE(r.owner, 'Sin asignar')) AS responsable"),
            'etiqueta_con_marcador': template("CASE WHEN __formula_0__ IS NULL THEN 'x' ELSE __formula_0__ END AS v", where='r.id > 0'),
        }.items():
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    compile_explicit_case_repair(explicit(sql_template))

    def test_conditionals_in_branches_are_rejected(self):
        for branch in [{'condition_sql': "COALESCE(r.band, 'A') = 'A'", 'result_sql': '5'},
                       {'condition_sql': "r.band = 'A'", 'result_sql': "CASE WHEN r.owner IS NULL THEN 1 ELSE r.elapsed END"}]:
            with self.subTest(branch=branch), self.assertRaises(ValueError):
                compile_explicit_case_repair(explicit(template(), [branch]))

    def test_rejected_template_never_reaches_the_database(self):
        result, database = repair_path(template(where='r.elapsed > COALESCE(__formula_0__, 24)'))
        self.assertIsInstance(result, ValueError)
        database.assert_not_called()


class CoalesceResidualTests(unittest.TestCase):
    """I2: un COALESCE que da valor al residuo de un CASE es un residuo."""

    def test_coalesce_fallback_of_a_case_is_rejected(self):
        for sql in [
            "SELECT COUNT(*) FROM ops.records r WHERE r.elapsed > COALESCE(CASE WHEN r.band = 'A' THEN 5 WHEN r.band = 'B' THEN 20 END, 24)",
            "SELECT COALESCE(CASE WHEN r.band = 'A' THEN 5 END, r.elapsed, 24) AS objetivo FROM ops.records r",
            "SELECT COALESCE((CASE WHEN r.band = 'A' THEN 5 ELSE NULL END), 0) AS objetivo FROM ops.records r",
        ]:
            with self.subTest(sql=sql):
                rejected(self, sql)

    def test_coalesce_without_case_or_with_null_fallback_is_unchanged(self):
        for sql in [
            "SELECT COALESCE(r.owner, 'Sin asignar') AS responsable FROM ops.records r",
            "SELECT COUNT(*) FROM ops.records r GROUP BY COALESCE(r.owner, 'Sin asignar')",
            "SELECT COALESCE(CASE WHEN r.band = 'A' THEN 5 END, NULL) AS objetivo FROM ops.records r",
            "SELECT COUNT(*) FROM ops.records r WHERE r.elapsed > COALESCE(r.target, r.limit_hours)",
        ]:
            with self.subTest(sql=sql):
                guard(sql)


if __name__ == '__main__':
    unittest.main(verbosity=2)
