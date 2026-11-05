"""Regresión acumulada: validación real de E6 I3 fallida (SLA por agente).

Pregunta: "Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad
HIGH han incumplido su SLA por cada agente asignado? Muestra el nombre del
agente e incluye los casos sin agente como «Sin asignar»." Resultado real:
solo respondió la parte documental; el paso SQL falló y no se ejecutó SQL.

Causa observada localmente con los dos SQL exactos del log y el criterio
documental activo:
- SQL 1 (generación), tres CASE rechazados:
  [1] la etiqueta del SELECT, porque su alias agent_name se reutiliza en
      ORDER BY agent_name;
  [2] el CASE del SLA, cuyo ELSE extiende la fórmula de los abiertos a
      cualquier estado distinto de CLOSED (rechazo justificado, se conserva);
  [3] la copia de la etiqueta en GROUP BY, fuera de la proyección.
- SQL 2 (única reparación): el SLA queda sin ELSE (admitido) y la etiqueta
  cumple la forma de I3 con el CTE como origen; se rechaza SOLO por
  ORDER BY agent_name. Sin ese orden, con ORDER BY a.agent_name o con otro
  alias, se acepta: el CTE no influye.

Defecto de representación: la barrera devolvía un único mensaje genérico
("usa un resultado indeterminado…") para cualquier CASE. Aplicado a la
etiqueta, empujaba a convertirla en NULL; además no indicaba qué CASE ni que
el problema era el alias, y la reparación conservó ORDER BY agent_name. El
motivo del rechazo de la reparación tampoco quedaba en el log.

Corrección (sin ampliar exenciones):
- la barrera enumera todos los CASE rechazados con su motivo; una etiqueta de
  valor nulo recibe el motivo concreto (fuera de la proyección, residuo no
  admitido o resultado reutilizado, con el alias) y la indicación de
  conservarla; el resto conserva el motivo de residuo general;
- SQLService registra [SQL REPAIR FAILED] con el motivo del rechazo de la
  reparación;
- la pauta de generación indica ordenar por columnas de origen cualificadas
  y no usar como alias de la etiqueta un nombre de columna.

Real: barrera, validate_sql_semantics, validate_sql_operation y SQLService
(ask, _execute_checked). Simulado: generación, reparación y revisores LLM,
validate_sql estructural y PostgreSQL.
"""
from verificar_ausencia_relacion import *
from backend.app.services.sql_semantic_validator_service import presentation_expression_starts as starts_of
from soporte_citas_sql import validating, with_unit_classification  # revisión 16 (M16)

SLA_QUESTION = ('Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA '
                'por cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como '
                '«Sin asignar».')
# SQL exactos del log de la validación real (trace 24a41ca92e07).
SQL_1 = ("SELECT\n  CASE\n    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'\n    ELSE a.agent_name\n"
         "  END AS agent_name,\n  COUNT(*) AS case_count\nFROM support.cases c\nLEFT JOIN support.agents a\n"
         "  ON a.agent_id = c.assigned_agent_id\nWHERE c.priority = 'HIGH'\n  AND (\n    CASE\n"
         "      WHEN c.status = 'CLOSED' THEN c.closed_at - c.created_at\n      ELSE CURRENT_TIMESTAMP - c.created_at\n"
         "    END > INTERVAL '8 hours'\n  )\nGROUP BY\n  c.assigned_agent_id,\n  CASE\n"
         "    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'\n    ELSE a.agent_name\n  END\n"
         "ORDER BY agent_name ASC;")
SQL_2 = ("WITH sla_breached_cases AS (\n  SELECT\n    c.case_id,\n    c.assigned_agent_id\n  FROM support.cases c\n"
         "  WHERE c.priority = 'HIGH'\n    AND (\n      CASE\n"
         "        WHEN c.status = 'CLOSED' THEN c.closed_at - c.created_at\n"
         "        WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN CURRENT_TIMESTAMP - c.created_at\n"
         "      END\n    ) > INTERVAL '8 hours'\n)\nSELECT\n  CASE\n    WHEN sbc.assigned_agent_id IS NULL THEN 'Sin asignar'\n"
         "    ELSE a.agent_name\n  END AS agent_name,\n  COUNT(*) AS case_count\nFROM sla_breached_cases sbc\n"
         "LEFT JOIN support.agents a\n  ON a.agent_id = sbc.assigned_agent_id\nGROUP BY\n  sbc.assigned_agent_id,\n"
         "  a.agent_name\nORDER BY\n  agent_name ASC;")
# Forma admitida: la misma reparación ordenando por la columna de origen y
# con un alias de etiqueta distinto de los nombres de columna.
SQL_ADMITTED = SQL_2.replace('END AS agent_name', 'END AS agente').replace(
    'ORDER BY\n  agent_name ASC', 'ORDER BY\n  a.agent_name ASC')

SLA_SCOPE_AGENT = {'scope_id': 'scope_cobalto_cases_sla_by_agent', 'domain': 'cobalto', 'entity': 'support.cases',
                   'criteria': {
                       'population': {'statement': 'Casos de soporte de Cobalto.', 'origin': 'user',
                                      'evidence_quote': '¿cuántos casos de prioridad HIGH han incumplido su SLA por cada agente asignado?'},
                       'priority': {'statement': 'Casos con prioridad HIGH.', 'origin': 'user',
                                    'evidence_quote': 'casos de prioridad HIGH'},
                       'sla_rule': {'statement': 'Casos que han incumplido el SLA documentado de Cobalto.',
                                    'origin': 'documentation',
                                    'evidence_quote': 'Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por cada agente asignado?'}}}
RULE_TEXT = ('Para casos cerrados ( CLOSED ), se calcula desde la fecha de creación hasta la fecha de cierre.\n'
             'Un caso incumple el SLA cuando el tiempo transcurrido es estrictamente mayor al SLA objetivo de su prioridad.')
LEVELS_TEXT = 'Prioridad: HIGH\nSLA objetivo: 8 horas'
SLA_DEPENDENCY = json.dumps([{'step_id': 'step_1', 'tool': 'rag_search', 'status': 'success',
                              'result': [{'text': RULE_TEXT}, {'text': LEVELS_TEXT}]}], ensure_ascii=False)
SLA_AGENT_SCHEMA = {'domain': 'cobalto', 'tables': [
    {'qualified_name': 'support.cases', 'columns': [{'name': n, 'type': t} for n, t in [
        ('case_id', 'integer'), ('assigned_agent_id', 'integer'), ('priority', 'text'), ('status', 'text'),
        ('created_at', 'timestamp'), ('closed_at', 'timestamp')]]},
    {'qualified_name': 'support.agents', 'columns': [{'name': 'agent_id', 'type': 'integer'},
                                                     {'name': 'agent_name', 'type': 'text'}]}]}


def barrier_message(sql):
    try:
        guard(sql)
    except ValueError as error:
        return str(error)
    return None


def reviews():
    """Revisores coherentes: citan líneas del candidato recibido y el documento
    literal (las citas SQL se traducen con soporte_citas_sql)."""
    def parse(**kwargs):
        fmt = kwargs['text_format']
        reviewed = request_sql(kwargs)
        if fmt is vm.SQLCriteriaReview:
            return SimpleNamespace(output_parsed=validating(vm.SQLCriteriaReview, kwargs).model_validate(with_sql_refs({'checks': [
                {'key': 'population', 'covered': True, 'sql_fragments': ['FROM support.cases c'], 'reason': 'Casos.'},
                {'key': 'priority', 'covered': True, 'sql_fragments': ["c.priority = 'HIGH'"], 'reason': 'HIGH.'},
                {'key': 'sla_rule', 'covered': True, 'sql_fragments': ["> INTERVAL '8 hours'"], 'reason': 'Objetivo HIGH.'}]},
                reviewed)))
        checks = [{'aspect': aspect, 'assessment': 'verified', 'reason': 'Ramas cerradas y abiertas; el resto, NULL.',
                   'document_quotes': [RULE_TEXT.split('\n')[1]],
                   'sql_fragments': ["WHEN c.status = 'CLOSED' THEN c.closed_at - c.created_at"]}
                  for aspect in ['branches', 'default_behavior', 'missing_data', 'inconsistent_data']]
        # Revisión 13 (P1): clasificación explícita de las dos unidades de
        # RULE_TEXT; la segunda con los cuatro aspectos que el revisor verifica.
        closing = "WHEN c.status = 'CLOSED' THEN c.closed_at - c.created_at"
        conditions = [{'document_quote': RULE_TEXT.split('\n')[0], 'aspect': 'branches', 'status': 'implemented',
                       'sql_fragments': [closing], 'reason': 'Rama de cerrados.'}]
        conditions += [{'document_quote': RULE_TEXT.split('\n')[1], 'aspect': aspect, 'status': 'implemented',
                        'sql_fragments': [closing], 'reason': 'Umbral estricto.'}
                       for aspect in ['branches', 'default_behavior', 'missing_data', 'inconsistent_data']]
        # Revisión 16: el esquema exige clasificar también LEVELS_TEXT (HIGH -> 8 horas).
        conditions += [{'document_quote': LEVELS_TEXT, 'aspect': 'branches', 'status': 'implemented',
                        'sql_fragments': ["> INTERVAL '8 hours'"], 'reason': 'Objetivo de HIGH.'}]
        return SimpleNamespace(output_parsed=validating(fmt, kwargs).model_validate(with_document_refs(with_sql_refs({
            'valid': True, 'errors': [], 'grouping_kind': 'entity',
            'entity_grouping_checks': [{'entity': 'support.agents', 'identity_columns': ['support.cases.assigned_agent_id'],
                                        'preserved': True, 'identity_sql_fragments': ['GROUP BY sbc.assigned_agent_id,'],
                                        'reason': 'Agrupa por la clave del agente.'}],
            'documentary_applicability_checks': [{
                'key': 'sla_rule', 'valid': True, 'mode': 'selection', 'reason': 'La prioridad HIGH fija 8 horas.',
                'document_quotes': [LEVELS_TEXT], 'sql_fragments': ["> INTERVAL '8 hours'"],
                'applicability_columns': [], 'selection_criterion_keys': ['priority'], 'formula_checks': checks,
                'conditions': conditions}]},
            reviewed), request_fragments(kwargs))))
    return Mock(side_effect=parse)


def sla_path(first_sql, repaired_sql):
    """SQLService.ask real: generación → validación → única reparación → validación."""
    def generation(sql):
        result = gm.SQLGenerationResult(answerable=True, sql=sql, structured_query=None,
                                        tables_used=['support.cases', 'support.agents'], explanation='SLA por agente')
        object.__setattr__(result, '_requires_full_sql', True)
        return result
    obj = sm.SQLService.__new__(sm.SQLService)
    obj.text_to_sql = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(parse=reviews())),
                                      generate=Mock(return_value=generation(first_sql)),
                                      repair=Mock(return_value=generation(repaired_sql)))
    question = SLA_QUESTION + MARKER + json.dumps(SLA_SCOPE_AGENT, ensure_ascii=False)
    output = io.StringIO()
    with patch.object(sm, 'validate_sql'), patch.object(vm, 'build_sql_context', return_value='Texto'), \
         patch.object(vm, 'get_domain_schema', return_value=SLA_AGENT_SCHEMA), \
         patch.object(sm, 'execute_read_only_sql', side_effect=lambda sql, domain: {
             'columns': ['agente', 'case_count'], 'rows': [], 'row_count': 0, 'returned_row_count': 0,
             'total_row_count': 0, 'truncated': False, 'generated_sql': sql, 'tables_used': []}) as database, \
         contextlib.redirect_stdout(output):
        try:
            result = obj.ask(question, 'cobalto', dependency_context=SLA_DEPENDENCY)
        except ValueError as error:
            result = error
    return result, database, obj, output.getvalue()


class ObservedRejectionTests(unittest.TestCase):
    """Qué CASE y qué comprobación rechaza cada intento registrado."""

    def test_first_sql_lists_its_three_rejected_cases(self):
        message = barrier_message(SQL_1)
        self.assertIn('Cobertura estructural no acreditada en 3 expresión(es) CASE', message)
        first, second, third = message.split(' [')[1:]
        self.assertIn("ELSE a . agent_name END", first)
        self.assertIn('se reutiliza (su alias agent_name aparece sin cualificar fuera del elemento)', first)
        self.assertIn('ELSE CURRENT_TIMESTAMP - c . created_at END', second)
        self.assertIn('alternativa residual que asigna un valor o fórmula', second)
        self.assertIn('fuera de un elemento completo de la proyección principal', third)

    def test_sla_else_rejection_is_kept(self):
        labels_fixed = SQL_1.replace('END AS agent_name', 'END AS agente').replace(
            "GROUP BY\n  c.assigned_agent_id,\n  CASE\n    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'\n"
            "    ELSE a.agent_name\n  END", 'GROUP BY\n  c.assigned_agent_id,\n  a.agent_name').replace(
            'ORDER BY agent_name', 'ORDER BY a.agent_name')
        message = barrier_message(labels_fixed)
        self.assertIn('en 1 expresión(es) CASE', message)
        self.assertIn('ELSE CURRENT_TIMESTAMP - c . created_at END', message)
        self.assertIn('alternativa residual', message)

    def test_repaired_sql_fails_only_by_alias_reuse(self):
        message = barrier_message(SQL_2)
        self.assertIn('en 1 expresión(es) CASE', message)
        self.assertIn('CASE WHEN sbc . assigned_agent_id IS NULL', message)
        self.assertIn('su alias agent_name aparece sin cualificar fuera del elemento', message)
        self.assertNotIn('alternativa residual', message)
        self.assertNotIn("c . status", message)

    def test_cte_is_not_the_cause(self):
        for name, sql in {
            'sin_orden': SQL_2.replace('\nORDER BY\n  agent_name ASC', ''),
            'orden_cualificado': SQL_2.replace('ORDER BY\n  agent_name ASC', 'ORDER BY\n  a.agent_name ASC'),
            'otro_alias': SQL_2.replace('END AS agent_name', 'END AS agente'),
            'admitida': SQL_ADMITTED,
        }.items():
            with self.subTest(name):
                self.assertIsNone(barrier_message(sql))

    def test_admitted_form_uses_the_i3_route(self):
        tokens, starts = starts_of(SQL_ADMITTED)
        self.assertEqual([' '.join(tokens[index:index + 6]) for index in starts],
                         ['CASE WHEN sbc . assigned_agent_id IS'])


class LabelGuidanceTests(unittest.TestCase):
    """El motivo de una etiqueta no pide convertirla en NULL ni eliminarla."""

    def test_label_reasons_keep_the_label(self):
        for sql in (SQL_2, listing(tail=' ORDER BY agente'), f"SELECT COUNT(*) FROM support.cases c {JOIN} GROUP BY {ABSENCE}",
                    listing(join='JOIN support.agents a ON a.agent_id = c.assigned_agent_id')):
            with self.subTest(sql=sql[:60]):
                message = barrier_message(sql)
                self.assertIn('etiqueta de valor nulo', message)
                self.assertIn('no la sustituyas por NULL ni la elimines', message)
                self.assertNotIn('Usa un resultado indeterminado', message)

    def test_other_cases_keep_the_general_reason(self):
        for sql in ["SELECT CASE WHEN c.closed_at IS NULL THEN 'Abierto' ELSE 'Cerrado' END AS estado FROM support.cases c",
                    "SELECT CASE WHEN c.hours IS NULL THEN 0 ELSE c.hours END AS horas FROM support.cases c",
                    "SELECT CASE WHEN c.priority = 'HIGH' THEN 4 ELSE 24 END AS horas FROM support.cases c"]:
            with self.subTest(sql=sql[:60]):
                message = barrier_message(sql)
                self.assertIn('alternativa residual', message)
                self.assertNotIn('etiqueta de valor nulo', message)

    def test_generation_guidance_on_ordering(self):
        from backend.app.services.text_to_sql_service import SYSTEM_PROMPT
        self.assertRegex(SYSTEM_PROMPT, r'(?s)Si ordenas, hazlo por las columnas\s+de origen cualificadas'
                                        r'.*alias\s+distinto de los nombres de columna')


class RepairPathTests(unittest.TestCase):
    """Generación → rechazo justificado → única reparación → validación."""

    def test_observed_sequence_fails_with_specific_diagnostics(self):
        result, database, obj, log = sla_path(SQL_1, SQL_2)
        self.assertIsInstance(result, ValueError)
        database.assert_not_called()
        obj.text_to_sql.repair.assert_called_once()
        repair_error = obj.text_to_sql.repair.call_args.kwargs['database_error']
        self.assertIn('en 3 expresión(es) CASE', repair_error)
        self.assertIn('su alias agent_name aparece sin cualificar', repair_error)
        failed = [line for line in log.splitlines() if line.startswith('[SQL REPAIR FAILED]')]
        self.assertEqual(len(failed), 1)
        self.assertIn('su alias agent_name aparece sin cualificar fuera del elemento', failed[0])

    def test_admitted_repair_executes_keeping_selection_identity_and_label(self):
        result, database, obj, _ = sla_path(SQL_1, SQL_ADMITTED)
        self.assertNotIsInstance(result, Exception, result)
        self.assertTrue(result['sql_repaired'])
        obj.text_to_sql.repair.assert_called_once()
        database.assert_called_once()
        executed = database.call_args.kwargs['sql']
        self.assertEqual(executed, SQL_ADMITTED)
        for fragment in ["WHERE c.priority = 'HIGH'",
                         "WHEN c.status = 'CLOSED' THEN c.closed_at - c.created_at",
                         "WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN CURRENT_TIMESTAMP - c.created_at",
                         "> INTERVAL '8 hours'",
                         "GROUP BY\n  sbc.assigned_agent_id,\n  a.agent_name",
                         "WHEN sbc.assigned_agent_id IS NULL THEN 'Sin asignar'\n    ELSE a.agent_name"]:
            self.assertIn(fragment, executed)


if __name__ == '__main__':
    unittest.main(verbosity=2)
