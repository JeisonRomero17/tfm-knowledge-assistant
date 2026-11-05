"""Regresión acumulada: etiquetas de salida y barrera CASE documental (E6).

Con un criterio documental vigente, assert_documentary_case_residuals revisa
todos los CASE y exige que la rama residual sea NULL o FALSE, o inalcanzable.
Un CASE que solo sustituye un valor ausente ('Sin asignar' cuando la columna
es NULL) se rechazaba.

Exención acotada (revisiones 2 y 3). Solo `CASE WHEN col IS NULL THEN '<texto>'
ELSE col END`:
- el residuo devuelve la misma columna evaluada, sin cambios (equivale a
  COALESCE, que la barrera nunca revisó);
- es un elemento completo de la proyección principal;
- su resultado no se reutiliza por alias, posición o DISTINCT.

Garantía acreditada: la rama residual no atribuye ningún valor ni fórmula a
otras categorías. No se acredita que la rama explícita sea solo presentación:
una regla documental basada en nulidad puede escribirse así. Su contenido
queda como el de cualquier rama explícita, que esta barrera nunca validó.

Cambios respecto a la primera versión de esta suite (exención más amplia,
retirada). Ahora se rechazan:
- varias ramas WHEN;
- `IS NOT NULL` (la variante con ELSE NULL sigue aceptada, por la regla
  general);
- resultados de columna distinta en la rama residual;
- DISTINCT y ORDER BY por el alias.

Revisión 3: la etiqueta debe ser texto. La variante numérica
(`THEN 0 ELSE c.hours`) pasa a rechazada: un número sustituye el dato ausente,
como el COALESCE(end_value, 100) que verificar_reparacion_explicita.py ya
rechazaba en la reparación.

La prueba que llegaba al revisor y fallaba por evidencia se sustituye por un
recorrido completo coherente que termina ejecutando la consulta.

Simulado: respuestas LLM del revisor de criterios y del de operación,
validate_sql estructural y PostgreSQL (execute_read_only_sql). Real: barrera
estructural, validate_sql_semantics, validate_sql_operation y
SQLService._execute_checked.
"""
from verificar_turnos_conversacion import *
from backend.app.services.sql_semantic_validator_service import assert_documentary_case_residuals as guard
from soporte_citas_sql import (sql_refs, request_refs, request_sql, with_sql_refs, FOREIGN_CANDIDATE,
                               request_fragments, with_document_refs)
from soporte_citas_sql import validating, with_unit_classification  # revisión 16 (M16)
import soporte_citas_sql as SOPORTE_R18  # revisión 18: fragmentos y respuesta que recibe la comprobación

LABEL = "CASE WHEN c.assignee IS NULL THEN 'Sin asignar' ELSE c.assignee END"
FORMULA = ("CASE WHEN c.priority = 'HIGH' THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0 "
           "ELSE NULL END")


def rejected(test, sql):
    with test.assertRaisesRegex(ValueError, 'Cobertura estructural'):
        guard(sql)


class IdentityLabelAcceptedTests(unittest.TestCase):

    def test_recorded_label_with_documentary_formula(self):
        guard(f"SELECT c.id, {LABEL} AS responsable, {FORMULA} AS horas "
              "FROM support.cases c WHERE c.priority = 'HIGH'")

    def test_accepted_forms(self):
        for sql in [
            f"SELECT {LABEL} AS responsable FROM support.cases c",
            f"SELECT {LABEL} responsable, c.id FROM support.cases c",
            f"SELECT c.id, {LABEL} FROM support.cases c",
            "SELECT CASE WHEN (c.assignee IS NULL) THEN ('Sin asignar') ELSE (c.assignee) END AS r FROM support.cases c",
            f"WITH base AS (SELECT * FROM support.cases) SELECT {LABEL} AS responsable FROM base c",
            f"SELECT {LABEL} AS responsable FROM support.cases c ORDER BY c.id LIMIT 5",
        ]:
            with self.subTest(sql=sql):
                guard(sql)

    def test_else_null_is_still_accepted_by_the_general_rule(self):
        guard("SELECT CASE WHEN c.closed_at IS NOT NULL THEN c.closed_at ELSE NULL END AS cierre FROM support.cases c")


class NullityRuleAdversarialTests(unittest.TestCase):
    """Reglas documentales basadas en nulidad: sin residuo identidad, rechazadas."""

    def test_nullity_classifications_are_rejected(self):
        for name, sql in {
            'complemento_literal': "SELECT CASE WHEN c.closed_at IS NULL THEN 'Abierto' ELSE 'Cerrado' END AS estado FROM support.cases c",
            'is_not_null': "SELECT CASE WHEN c.closed_at IS NOT NULL THEN 'Cerrado' ELSE 'Abierto' END AS estado FROM support.cases c",
            'objetivo_por_nulidad': "SELECT CASE WHEN c.priority IS NULL THEN 24 ELSE 4 END AS objetivo FROM support.cases c",
            'residuo_otra_columna': "SELECT CASE WHEN c.assignee IS NULL THEN 'Cola general' ELSE c.team END AS destino FROM support.cases c",
            'residuo_calculado': "SELECT CASE WHEN c.closed_at IS NULL THEN 'Abierto' ELSE c.closed_at::text END AS estado FROM support.cases c",
            'varias_ramas': "SELECT CASE WHEN c.team IS NULL THEN 'Sin equipo' WHEN c.assignee IS NULL THEN 'Sin asignar' ELSE c.assignee END AS r FROM support.cases c",
            'nulidad_y_valor': "SELECT CASE WHEN c.assignee IS NULL OR c.assignee = '' THEN 'Sin asignar' ELSE c.assignee END AS r FROM support.cases c",
            'case_simple': "SELECT CASE c.assignee WHEN NULL THEN 'Sin asignar' ELSE c.assignee END AS r FROM support.cases c",
            'etiqueta_columna': "SELECT CASE WHEN c.assignee IS NULL THEN c.team ELSE c.assignee END AS r FROM support.cases c",
            # Revisión 3: un número sustituye el dato ausente; no es presentación.
            'etiqueta_numerica': "SELECT CASE WHEN c.hours IS NULL THEN 0 ELSE c.hours END AS horas FROM support.cases c",
        }.items():
            with self.subTest(name):
                rejected(self, sql)

    def test_identity_label_does_not_shelter_a_nullity_rule(self):
        rejected(self, f"SELECT {LABEL} AS r, CASE WHEN c.closed_at IS NULL THEN 'Abierto' ELSE 'Cerrado' END AS e "
                       "FROM support.cases c")


class ResultReuseAdversarialTests(unittest.TestCase):
    """El resultado no puede volver a usarse para filtrar, agrupar u ordenar."""

    def test_reuse_is_rejected(self):
        for name, sql in {
            'order_by_alias': f"SELECT {LABEL} AS responsable FROM support.cases c ORDER BY responsable LIMIT 5",
            'group_by_alias': f"SELECT {LABEL} AS responsable, COUNT(*) FROM support.cases c GROUP BY responsable",
            'group_by_posicion': f"SELECT {LABEL} AS responsable, COUNT(*) FROM support.cases c GROUP BY 1",
            'order_by_posicion': f"SELECT c.id, {LABEL} AS responsable FROM support.cases c ORDER BY 2",
            'sin_alias_posicion': f"SELECT {LABEL}, COUNT(*) FROM support.cases c GROUP BY 1",
            'distinct': f"SELECT DISTINCT {LABEL} AS responsable FROM support.cases c",
            'alias_igual_a_columna': f"SELECT {LABEL} AS assignee FROM support.cases c WHERE assignee IS NULL",
            'alias_citado': f'SELECT {LABEL} AS "Responsable" FROM support.cases c ORDER BY "Responsable"',
            'having_alias': f"SELECT {LABEL} AS r, COUNT(*) AS n FROM support.cases c GROUP BY c.assignee HAVING r <> 'x'",
            'subconsulta_filtrada': f"SELECT r FROM (SELECT {LABEL} AS r FROM support.cases c) t WHERE r = 'Sin asignar'",
            'cte_filtrada': f"WITH t AS (SELECT {LABEL} AS r FROM support.cases c) SELECT r FROM t WHERE r <> 'x'",
            'union': f"SELECT {LABEL} AS r FROM support.cases c UNION SELECT {LABEL} AS r FROM support.cases c",
            'predicado': f"SELECT c.id FROM support.cases c WHERE ({LABEL}) = 'Sin asignar'",
            'agregado': "SELECT COUNT(CASE WHEN c.assignee IS NULL THEN 'x' ELSE c.assignee END) FROM support.cases c",
            'aritmetica': "SELECT CASE WHEN c.hours IS NULL THEN 0 ELSE c.hours END + 4 AS total FROM support.cases c",
            'concatenacion': f"SELECT {LABEL} || ' (equipo)' AS etiqueta FROM support.cases c",
            'funcion': f"SELECT UPPER({LABEL}) AS etiqueta FROM support.cases c",
            'group_by_expresion': f"SELECT COUNT(*) FROM support.cases c GROUP BY {LABEL}",
            'order_by_expresion': f"SELECT c.id FROM support.cases c ORDER BY {LABEL}",
            'join_on': f"SELECT c.id FROM support.cases c JOIN teams t ON t.name = {LABEL}",
        }.items():
            with self.subTest(name):
                rejected(self, sql)

    def test_previous_guarantees_are_kept(self):
        for sql in [
            "SELECT CASE WHEN kind='X' THEN amount ELSE 99 END FROM records",
            "SELECT COUNT(*) FROM records WHERE CASE WHEN kind='X' THEN amount WHEN kind='Y' THEN amount+1 ELSE 7 END > 7",
            "SELECT CASE WHEN c.priority = 'HIGH' THEN 4 ELSE 24 END AS horas FROM support.cases c",
            "SELECT CASE WHEN c.hours > 4 THEN 'Incumple' ELSE 'Cumple' END AS sla FROM support.cases c",
        ]:
            with self.subTest(sql=sql):
                rejected(self, sql)


# Recorrido completo con evidencia documental y respuestas coherentes.
SCOPE_LABEL = copy.deepcopy(SCOPE_RULE)
SCHEMA_LABEL = {'domain': 'test', 'tables': [{'qualified_name': 'ops.records', 'columns': [
    {'name': 'id', 'type': 'integer'}, {'name': 'band', 'type': 'text'},
    {'name': 'elapsed', 'type': 'integer'}, {'name': 'owner', 'type': 'text'}]}]}
THRESHOLD = "r.elapsed > CASE WHEN r.band = 'A' THEN 5 WHEN r.band = 'B' THEN 20 ELSE NULL END"
SQL_WITH_LABEL = ("SELECT r.id, CASE WHEN r.owner IS NULL THEN 'Sin asignar' ELSE r.owner END AS responsable "
                  f"FROM ops.records r WHERE {THRESHOLD}")
ROWS = {'columns': ['id', 'responsable'], 'rows': [{'id': 1, 'responsable': 'Sin asignar'}, {'id': 2, 'responsable': 'Ana'}],
        'row_count': 2, 'returned_row_count': 2, 'total_row_count': 2, 'truncated': False, 'generated_sql': SQL_WITH_LABEL}


def coherent_reviews(sql, threshold=None):
    """Revisor de criterios y de operación con citas literales del SQL y del documento.

    threshold: fragmento literal de la fórmula en el SQL revisado (por defecto,
    la forma sin compilar)."""
    fragment = threshold or THRESHOLD
    def parse(**kwargs):
        # Citas SQL como referencias a líneas del candidato recibido (soporte_citas_sql).
        reviewed = request_sql(kwargs)
        fmt = kwargs['text_format']
        if fmt is vm.SQLCriteriaReview:
            data = {'checks': [
                {'key': 'population', 'covered': True, 'sql_fragments': ['FROM ops.records r'],
                 'reason': 'Todos los registros del dominio.'},
                {'key': 'rule', 'covered': True, 'sql_fragments': [fragment],
                 'reason': 'El objetivo depende de la banda documentada; otras bandas quedan indeterminadas.'}]}
        else:
            data = {'valid': True, 'errors': [], 'documentary_applicability_checks': [{
                'key': 'rule', 'valid': True, 'mode': 'row_dependent',
                'reason': 'Cada banda conserva su objetivo documental; las demás no reciben valor.',
                'document_quotes': [DOC], 'sql_fragments': [fragment],
                'applicability_columns': ['ops.records.band'], 'selection_criterion_keys': [],
                'formula_checks': [{'aspect': aspect,
                                    'assessment': 'verified' if aspect in ('branches', 'default_behavior') else 'not_applicable',
                                    'reason': 'Regla por banda; el residuo es NULL.',
                                    'document_quotes': [DOC], 'sql_fragments': [fragment]}
                                   for aspect in ['branches', 'default_behavior', 'missing_data', 'inconsistent_data']]}]}
            # Revisión 13 (P2): citas documentales por referencia a los fragmentos recibidos.
            # Primero las citas SQL: las condiciones derivadas llevan sus sql_lines.
            data = with_document_refs(with_sql_refs(data, reviewed), request_fragments(kwargs))
        return SimpleNamespace(output_parsed=validating(fmt, kwargs).model_validate(with_sql_refs(data, reviewed)))
    return SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse))))


def run_checked(sql):
    generation = gm.SQLGenerationResult(answerable=True, sql=sql, structured_query=None,
                                        tables_used=['ops.records'], explanation='Listado con objetivo documental')
    object.__setattr__(generation, '_requires_full_sql', True)
    obj = sm.SQLService.__new__(sm.SQLService)
    obj.text_to_sql = coherent_reviews(sql)
    question = 'Lista los registros que superan su objetivo y su responsable.' + MARKER + json.dumps(SCOPE_LABEL)
    with patch.object(sm, 'validate_sql'), patch.object(vm, 'build_sql_context', return_value='Texto'), \
         patch.object(vm, 'get_domain_schema', return_value=SCHEMA_LABEL), \
         patch.object(sm, 'execute_read_only_sql', return_value=copy.deepcopy(ROWS)) as database, \
         contextlib.redirect_stdout(io.StringIO()):
        try:
            return obj._execute_checked(generation, question, 'test', None), database, obj
        except ValueError as error:
            return error, database, obj


class FullPathTests(unittest.TestCase):
    """Validación SQL completa con criterio documental: la consulta válida se ejecuta."""

    def test_valid_query_with_label_is_accepted_and_executed(self):
        result, database, obj = run_checked(SQL_WITH_LABEL)
        self.assertNotIsInstance(result, Exception, result)
        database.assert_called_once()
        self.assertEqual(database.call_args.kwargs['sql'], SQL_WITH_LABEL)
        self.assertEqual(result['rows'], ROWS['rows'])
        formats = [call.kwargs['text_format'] for call in obj.text_to_sql.client.responses.parse.call_args_list]
        self.assertIs(formats[0], vm.SQLCriteriaReview)
        self.assertEqual(len(formats), 2)
        payload = obj.text_to_sql.client.responses.parse.call_args_list[1].kwargs['input'][-1]['content']
        # Revisión 18: la evidencia documental llega a la comprobación por regla, no a la operación.
        self.assertNotIn(DOC, payload)
        self.assertIn(DOC, [fragment['text'] for fragment in SOPORTE_R18._M18['fragments']])

    def test_same_path_blocks_a_nullity_rule_before_the_database(self):
        sql = SQL_WITH_LABEL.replace("ELSE r.owner END", "ELSE 'Asignado' END")
        result, database, obj = run_checked(sql)
        self.assertIsInstance(result, ValueError)
        self.assertIn('Cobertura estructural', str(result))
        database.assert_not_called()

    def test_same_path_blocks_label_reuse_before_the_database(self):
        result, database, _ = run_checked(SQL_WITH_LABEL + ' ORDER BY responsable LIMIT 1')
        self.assertIsInstance(result, ValueError)
        self.assertIn('Cobertura estructural', str(result))
        database.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
