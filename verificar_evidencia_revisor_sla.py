"""Regresión acumulada: segunda validación real de E6 I3 (cita del revisor).

Repetición real (trace 06955e1749cf): de nuevo parcial. En los dos intentos,
la revisión LLM de criterios citó `END > INTERVAL '8 hours'` para sla_rule,
pero ambos candidatos contienen `END ) > INTERVAL '8 hours'`. El error de la
cita se lanzaba antes de la barrera CASE determinista, que nunca se ejecutó, y
la única reparación solo recibió el defecto de la cita: conservó el ELSE
temporal no acreditado y ORDER BY sobre el alias.

Revisión 6: la barrera se evalúa antes de la revisión LLM de criterios (mismo
presupuesto) y el rechazo separa `Estructura:` de `Evidencia del revisor:`.

Revisión 7 (opción A): los revisores ya no copian texto del SQL. Citan
referencias {candidate_id, line_from, line_to} a las líneas numeradas del
candidato exacto que reciben, y el backend reconstruye el fragmento desde ese
mismo candidato. La cita del revisor registrado corresponde a las líneas del
`END` y de `) > INTERVAL '8 hours'`: con referencias se reconstruye con el
paréntesis, sin alterar el SQL ni flexibilizar lexemas. Se rechazan las
referencias de otro candidato (obsoletas tras una reparación), fuera de rango,
invertidas, no enteras o a líneas sin código. Una referencia válida solo
acredita procedencia, no respaldo semántico: cobertura, aplicabilidad
documental y barrera estructural siguen igual.

Real: barrera, validate_sql_semantics, validate_sql_operation,
resolve_sql_refs y SQLService.ask. Simulado: generación, reparación y
revisores LLM (las revisiones registradas, con sus citas convertidas a líneas
por soporte_citas_sql), validate_sql y PostgreSQL.
"""
from verificar_reparacion_etiqueta_sla import *

# Candidatos exactos del log (trace 06955e1749cf).
CAND_1 = ("SELECT\n  CASE\n    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'\n    ELSE a.agent_name\n"
          "  END AS agent_name,\n  COUNT(*) AS case_count\nFROM support.cases AS c\nLEFT JOIN support.agents AS a\n"
          "  ON a.agent_id = c.assigned_agent_id\nWHERE c.priority = 'HIGH'\n  AND (\n    CASE\n"
          "      WHEN c.status = 'CLOSED' THEN c.closed_at - c.created_at\n      ELSE CURRENT_TIMESTAMP - c.created_at\n"
          "    END\n  ) > INTERVAL '8 hours'\nGROUP BY\n  c.assigned_agent_id,\n  a.agent_name,\n  CASE\n"
          "    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'\n    ELSE a.agent_name\n  END\nORDER BY agent_name ASC")
CAND_2 = ("SELECT\n  CASE\n    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'\n    ELSE a.agent_name\n"
          "  END AS agent_name,\n  COUNT(*) AS case_count\nFROM support.cases AS c\nLEFT JOIN support.agents AS a\n"
          "  ON a.agent_id = c.assigned_agent_id\nWHERE c.priority = 'HIGH'\n  AND (\n    CASE\n"
          "      WHEN c.status = 'CLOSED' THEN c.closed_at - c.created_at\n      ELSE CURRENT_TIMESTAMP - c.created_at\n"
          "    END\n  ) > INTERVAL '8 hours'\nGROUP BY\n  c.assigned_agent_id,\n  a.agent_name\nORDER BY\n  agent_name ASC")
SLA_FRAGMENTS = ['CASE', "WHEN c.status = 'CLOSED' THEN c.closed_at - c.created_at",
                 'ELSE CURRENT_TIMESTAMP - c.created_at', "END > INTERVAL '8 hours'"]
# Revisiones de criterios registradas (checks literales del log).
REVIEW_1 = {'checks': [
    {'key': 'population', 'covered': True, 'sql_fragments': ['FROM support.cases AS c', "WHERE c.priority = 'HIGH'"],
     'reason': 'Casos de soporte de Cobalto.'},
    {'key': 'priority', 'covered': True, 'sql_fragments': ["WHERE c.priority = 'HIGH'"], 'reason': 'HIGH.'},
    {'key': 'sla_rule', 'covered': True, 'sql_fragments': SLA_FRAGMENTS, 'reason': 'Comparación estricta con 8 horas.'}]}
REVIEW_2 = {'checks': [
    {'key': 'population', 'covered': True, 'sql_fragments': ['FROM support.cases AS c'], 'reason': 'Casos.'},
    {'key': 'priority', 'covered': True, 'sql_fragments': ["WHERE c.priority = 'HIGH'"], 'reason': 'HIGH.'},
    {'key': 'sla_rule', 'covered': True, 'sql_fragments': SLA_FRAGMENTS, 'reason': 'Comparación estricta con 8 horas.'}]}
# Forma admitida que conserva selección, etiqueta e identidad: ramas
# documentadas sin ELSE, alias de etiqueta distinto y orden por la columna.
ADMITTED = (CAND_2.replace('      ELSE CURRENT_TIMESTAMP - c.created_at\n',
                           "      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN CURRENT_TIMESTAMP - c.created_at\n")
            .replace('END AS agent_name', 'END AS agente').replace('ORDER BY\n  agent_name ASC', 'ORDER BY\n  a.agent_name ASC'))
REVIEW_ADMITTED = {'checks': [
    {'key': 'population', 'covered': True, 'sql_fragments': ['FROM support.cases AS c'], 'reason': 'Casos.'},
    {'key': 'priority', 'covered': True, 'sql_fragments': ["WHERE c.priority = 'HIGH'"], 'reason': 'HIGH.'},
    {'key': 'sla_rule', 'covered': True, 'reason': 'Ramas documentadas y comparación estricta con 8 horas.',
     'sql_fragments': ["WHEN c.status = 'CLOSED' THEN c.closed_at - c.created_at",
                       "WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN CURRENT_TIMESTAMP - c.created_at",
                       "END ) > INTERVAL '8 hours'"]}]}
SCOPE_RUN_2 = copy.deepcopy(SLA_SCOPE_AGENT)
SCOPE_RUN_2['criteria']['sla_rule']['evidence_quote'] = 'Según el SLA documentado de Cobalto'



from soporte_citas_sql import sql_refs, request_sql, with_sql_refs, FOREIGN_CANDIDATE
from soporte_citas_sql import validating, with_unit_classification  # revisión 16 (M16)

# La cita registrada `END > INTERVAL '8 hours'` quería señalar las líneas del
# END y de `) > INTERVAL '8 hours'`. Con referencias, el revisor cita esas
# líneas; aquí se expresa con su texto exacto para localizarlas.
LINES_INTENT = "END ) > INTERVAL '8 hours'"


def as_line_review(review):
    converted = copy.deepcopy(review)
    for check in converted['checks']:
        check['sql_fragments'] = [LINES_INTENT if fragment == "END > INTERVAL '8 hours'" else fragment
                                  for fragment in check['sql_fragments']]
    return converted


REVIEW_1_LINES, REVIEW_2_LINES = as_line_review(REVIEW_1), as_line_review(REVIEW_2)


def recorded_path(first_sql, repaired_sql, criteria_reviews):
    """SQLService.ask real con revisiones de criterios en orden (citas
    traducidas a líneas del candidato que recibe cada revisión) y una revisión
    de operación coherente (solo se alcanza si los criterios se acreditan)."""
    pending = list(criteria_reviews)
    operation = reviews()

    def parse(**kwargs):
        reviewed = request_sql(kwargs)
        if kwargs['text_format'] is vm.SQLCriteriaReview:
            return SimpleNamespace(output_parsed=validating(vm.SQLCriteriaReview, kwargs).model_validate(
                with_sql_refs(pending.pop(0), reviewed)))
        data = operation(**kwargs).output_parsed.model_dump()
        data['entity_grouping_checks'][0]['identity_sql_lines'] = sql_refs(reviewed, 'GROUP BY c.assigned_agent_id,')
        return SimpleNamespace(output_parsed=validating(kwargs['text_format'], kwargs).model_validate(data))

    def generation(sql):
        result = gm.SQLGenerationResult(answerable=True, sql=sql, structured_query=None,
                                        tables_used=['support.cases', 'support.agents'], explanation='SLA por agente')
        object.__setattr__(result, '_requires_full_sql', True)
        return result
    obj = sm.SQLService.__new__(sm.SQLService)
    client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
    obj.text_to_sql = SimpleNamespace(model='mock', client=client,
                                      generate=Mock(return_value=generation(first_sql)),
                                      repair=Mock(return_value=generation(repaired_sql)))
    question = SLA_QUESTION + MARKER + json.dumps(SCOPE_RUN_2, ensure_ascii=False)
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
    formats = [call.kwargs['text_format'] for call in client.responses.parse.call_args_list]
    payloads = [json.loads(call.kwargs['input'][-1]['content']) for call in client.responses.parse.call_args_list]
    return result, database, obj, output.getvalue(), formats, payloads


def failed_line(log):
    return next(line for line in log.splitlines() if line.startswith('[SQL REPAIR FAILED]'))


def ref(sql, start, end, code='SELECT'):
    return vm.SQLLineRef(candidate_id=vm.sql_candidate(sql)['sql_candidate_id'], line_from=start, line_to=end,
                         code=code)


class RecordedEvidenceTests(unittest.TestCase):
    """La cita registrada y su equivalente por referencias, sin flexibilizar."""

    def test_only_the_comparison_fragment_is_not_literal_as_copied_text(self):
        for sql in (CAND_1, CAND_2):
            self.assertEqual([fragment for fragment in SLA_FRAGMENTS if not vm.sql_fragment_matches(fragment, sql)],
                             ["END > INTERVAL '8 hours'"])

    def test_line_reference_rebuilds_the_parenthesis_without_altering_the_sql(self):
        for sql in (CAND_1, CAND_2):
            refs = [vm.SQLLineRef(**item) for item in sql_refs(sql, LINES_INTENT)]
            fragments, error = vm.resolve_sql_refs(refs, sql)
            self.assertIsNone(error)
            # El fragmento es el tramo exacto de la expresión citada, con el paréntesis.
            self.assertEqual(fragments, ["END\n  ) > INTERVAL '8 hours'"])
            self.assertIn(fragments[0], sql)
            self.assertEqual(refs[0].line_to - refs[0].line_from, 1)

    def test_both_candidates_keep_known_structural_defects(self):
        first, second = barrier_message(CAND_1), barrier_message(CAND_2)
        self.assertIn('en 3 expresión(es) CASE', first)
        self.assertIn('en 2 expresión(es) CASE', second)
        for message in (first, second):
            self.assertIn('su alias agent_name aparece sin cualificar', message)
            self.assertIn('ELSE CURRENT_TIMESTAMP - c . created_at END', message)
            self.assertIn('alternativa residual', message)
        self.assertIn('fuera de un elemento completo de la proyección principal', first)
        self.assertIsNone(barrier_message(ADMITTED))


class RecordedRunTests(unittest.TestCase):
    """Reproducción integrada con las revisiones registradas, citando líneas."""

    # Revisión 13 (P4a): un candidato rechazado por la barrera recibe la revisión
    # documental (operación) en lugar de la de criterios, con el mismo número de
    # llamadas. Por eso las listas de revisiones de criterios ya no incluyen la
    # del primer candidato.
    def test_reviewers_receive_the_numbered_candidate_of_each_attempt(self):
        _, _, _, _, _, payloads = recorded_path(CAND_1, ADMITTED, [REVIEW_ADMITTED])
        self.assertEqual([payload['sql'] for payload in payloads], [CAND_1, ADMITTED, ADMITTED])
        for payload in payloads:
            candidate = vm.sql_candidate(payload['sql'])
            self.assertEqual(payload['sql_candidate_id'], candidate['sql_candidate_id'])
            self.assertEqual('\n'.join(line['text'] for line in payload['sql_lines']), payload['sql'])
        self.assertNotEqual(payloads[0]['sql_candidate_id'], payloads[1]['sql_candidate_id'])

    def test_recorded_sequence_now_fails_only_on_structure(self):
        result, database, obj, log, formats, _ = recorded_path(CAND_1, CAND_2, [])
        self.assertIsInstance(result, ValueError)
        database.assert_not_called()
        obj.text_to_sql.repair.assert_called_once()
        repair_error = obj.text_to_sql.repair.call_args.kwargs['database_error']
        self.assertIn('Estructura: Cobertura estructural no acreditada en 3 expresión(es) CASE', repair_error)
        self.assertIn('su alias agent_name aparece sin cualificar', repair_error)
        self.assertIn('ELSE CURRENT_TIMESTAMP - c . created_at END', repair_error)
        self.assertNotIn('Evidencia del revisor', repair_error)
        failed = failed_line(log)
        self.assertIn('en 2 expresión(es) CASE', failed)
        self.assertNotIn('Evidencia del revisor', failed)
        # P4a: las dos llamadas disponibles son revisiones documentales (mismo número).
        self.assertEqual([fmt.__name__ for fmt in formats], ['AuthorizedDocumentaryOperationReview'] * 2)

    def test_repair_addressing_every_defect_reaches_an_admitted_sql(self):
        result, database, obj, _, formats, _ = recorded_path(CAND_1, ADMITTED, [REVIEW_ADMITTED])
        self.assertNotIsInstance(result, Exception, result)
        self.assertTrue(result['sql_repaired'])
        obj.text_to_sql.repair.assert_called_once()
        database.assert_called_once()
        executed = database.call_args.kwargs['sql']
        self.assertEqual(executed, ADMITTED)
        for fragment in ["WHERE c.priority = 'HIGH'",
                         "WHEN c.status = 'CLOSED' THEN c.closed_at - c.created_at",
                         "WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN CURRENT_TIMESTAMP - c.created_at",
                         "GROUP BY\n  c.assigned_agent_id,\n  a.agent_name",
                         "WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'\n    ELSE a.agent_name\n  END AS agente",
                         'ORDER BY\n  a.agent_name ASC']:
            self.assertIn(fragment, executed)
        self.assertNotIn('ELSE CURRENT_TIMESTAMP', executed)
        # P4a: documental sobre el candidato rechazado, criterios y operación sobre
        # el reparado; tres llamadas, como antes.
        self.assertEqual([formats[0].__name__, formats[1], formats[2].__name__],
                         ['AuthorizedDocumentaryOperationReview', vm.SQLCriteriaReview,
                          'AuthorizedDocumentaryOperationReview'])
        self.assertEqual(len(formats), 3)

    def test_admitted_sql_with_line_citations_needs_no_repair(self):
        result, database, obj, _, formats, _ = recorded_path(ADMITTED, ADMITTED, [REVIEW_ADMITTED])
        self.assertNotIsInstance(result, Exception, result)
        self.assertFalse(result['sql_repaired'])
        obj.text_to_sql.repair.assert_not_called()
        database.assert_called_once()
        self.assertEqual(len(formats), 2)


class LineReferenceValidationTests(unittest.TestCase):
    """Tipos, límites y rangos; referencias de otro candidato u obsoletas."""

    def test_reference_types_are_strict(self):
        candidate_id = vm.sql_candidate(ADMITTED)['sql_candidate_id']
        for bad in ['3', 3.0, True, None]:
            with self.subTest(bad=bad), self.assertRaises(Exception):
                vm.SQLLineRef.model_validate({'candidate_id': candidate_id, 'line_from': bad, 'line_to': 3})

    def test_invalid_ranges_and_candidates_are_rejected(self):
        total = len(ADMITTED.split('\n'))
        cases = {
            'fuera_de_rango': ([ref(ADMITTED, total, total + 1)], 'fuera del candidato'),
            'cero': ([ref(ADMITTED, 0, 1)], 'fuera del candidato'),
            'negativa': ([ref(ADMITTED, -2, 1)], 'fuera del candidato'),
            'invertida': ([ref(ADMITTED, 5, 4)], 'fuera del candidato'),
            'otro_candidato': ([ref(CAND_1, 1, 1)], 'otro candidato'),
            'inventado': ([vm.SQLLineRef(candidate_id=FOREIGN_CANDIDATE, line_from=1, line_to=1, code='SELECT')],
                          'otro candidato'),
            'una_mala_entre_buenas': ([ref(ADMITTED, 1, 1), ref(ADMITTED, total + 3, total + 3)], 'fuera del candidato'),
        }
        for name, (refs, reason) in cases.items():
            with self.subTest(name):
                # Revisión 16: modo estricto (la normalización se prueba en verificar_piloto_revision16).
                fragments, error = vm.resolve_sql_refs(refs, ADMITTED, normalize=False)
                self.assertIsNone(fragments)
                self.assertIn(reason, error)
        # Otro candidato se rechaza también con normalización.
        for name in ('otro_candidato', 'inventado'):
            with self.subTest(name + '_normalizado'):
                self.assertIn('otro candidato', vm.resolve_sql_refs(cases[name][0], ADMITTED)[1])

    def test_comment_only_lines_are_rejected(self):
        sql = ADMITTED + '\n-- WHERE c.priority = \'HIGH\''
        total = len(sql.split('\n'))
        fragments, error = vm.resolve_sql_refs([ref(sql, total, total)], sql, normalize=False)  # modo estricto
        self.assertIsNone(fragments)
        self.assertIn('sin código SQL', error)

    def test_stale_references_after_repair_are_rejected(self):
        # El revisor del intento 2 reutiliza las referencias del candidato 1.
        stale = {'checks': [
            {'key': key, 'covered': True, 'reason': 'Citas del SQL anterior.',
             'sql_lines': sql_refs(CAND_1, *fragments)}
            for key, fragments in [('population', ['FROM support.cases AS c']),
                                   ('priority', ["WHERE c.priority = 'HIGH'"]),
                                   ('sla_rule', [LINES_INTENT])]]}
        result, database, obj, log, _, _ = recorded_path(CAND_1, ADMITTED, [stale])
        self.assertIsInstance(result, ValueError)
        database.assert_not_called()
        obj.text_to_sql.repair.assert_called_once()
        failed = failed_line(log)
        self.assertIn('Evidencia del revisor: population: evidencia SQL no verificable (referencia de otro candidato SQL)', failed)
        self.assertNotIn('Estructura:', failed)

    def test_out_of_range_reference_in_the_full_path_is_rejected(self):
        total = len(ADMITTED.split('\n'))
        review = copy.deepcopy(REVIEW_ADMITTED)
        # Revisión 16: una referencia fuera de rango con code ÚNICO se normaliza
        # (verificar_piloto_revision16); con code ambiguo (c.created_at aparece 2
        # veces) sigue rechazándose en el recorrido completo.
        # Revisión 17 (B1): sla_rule ya no se revisa en la revisión de criterios (la
        # acredita la revisión documental); la garantía sobre las citas de esta
        # revisión se prueba con un criterio de usuario (priority).
        review['checks'][1] = {'key': 'priority', 'covered': True, 'reason': 'Fuera de rango.',
                               'sql_lines': [ref(ADMITTED, total, total + 4, 'c.created_at').model_dump()]}
        result, database, _, log, _, _ = recorded_path(ADMITTED, ADMITTED, [review, review])
        self.assertIsInstance(result, ValueError)
        database.assert_not_called()
        self.assertIn('priority: evidencia SQL no verificable (líneas', failed_line(log))
        self.assertIn('la expresión citada aparece 2 veces', failed_line(log))


class LineReferenceContractTests(unittest.TestCase):
    """El contrato del LLM y las instrucciones piden referencias, no texto SQL."""

    def test_strict_schemas_use_integer_line_references(self):
        from openai.lib._pydantic import to_strict_json_schema
        for model in (vm.SQLCriteriaReview, vm.SQLOperationReview):
            with self.subTest(model=model.__name__):
                text = json.dumps(to_strict_json_schema(model))
                self.assertNotIn('sql_fragments', text)
                self.assertIn('line_from', text)
        ref_schema = to_strict_json_schema(vm.SQLLineRef)
        self.assertEqual(ref_schema['properties']['line_from']['type'], 'integer')
        self.assertEqual(sorted(ref_schema['required']), ['candidate_id', 'code', 'line_from', 'line_to'])

    def test_reviewer_instructions_no_longer_ask_for_copied_sql(self):
        for prompt in (vm.CRITERION_REVIEW_PROMPT, vm.OPERATION_REVIEW_PROMPT):
            self.assertNotIn('sql_fragments', prompt)
            self.assertNotIn('fragmentos literales del SQL', prompt)
            self.assertIn('sql_lines', prompt)

    def test_operation_reviewer_instructions_use_references(self):
        _, _, obj, _, _, _ = recorded_path(ADMITTED, ADMITTED, [REVIEW_ADMITTED])
        call = obj.text_to_sql.client.responses.parse.call_args_list[1].kwargs
        developer = next(item['content'] for item in call['input'] if item['role'] == 'developer')
        self.assertNotIn('sql_fragments LITERALES', developer)
        self.assertNotIn('fragmentos SQL literales', developer)
        self.assertIn('sql_lines', developer)
        payload = json.loads(call['input'][-1]['content'])
        self.assertEqual(payload['sql_candidate_id'], vm.sql_candidate(ADMITTED)['sql_candidate_id'])


MIXED_SQL = ("SELECT c.case_id\nFROM support.cases c\n"
             "WHERE c.priority = 'HIGH' AND c.title <> 'c.status = ''OPEN''' -- AND c.status = 'CLOSED'\n"
             "/* bloque\nAND c.status = 'OPEN'\n*/\nAND c.title <> 'x\nAND c.status = ''OPEN''\ny'")


def resolve(sql, start, end, code):
    return vm.resolve_sql_refs([ref(sql, start, end, code)], sql)


class LiteralAndCommentEvidenceTests(unittest.TestCase):
    """Lo que solo aparece dentro de un literal o un comentario no es código,
    aunque comparta línea con código ejecutable; las comparaciones con
    literales siguen siendo evidencia válida."""

    def test_previous_literal_counterexample_is_rejected(self):
        sql = "SELECT COUNT(*) FROM support.cases c\nORDER BY 1; SELECT 'WHERE c.priority = 1';"
        fragments, error = resolve(sql, 2, 2, 'WHERE c.priority = 1')
        self.assertIsNone(fragments)
        self.assertIn('no aparece como código', error)

    def test_legitimate_condition_with_a_literal_is_accepted(self):
        fragments, error = resolve(MIXED_SQL, 3, 3, "c.priority = 'HIGH'")
        self.assertIsNone(error)
        self.assertEqual(fragments, ["c.priority = 'HIGH'"])

    def test_code_and_literal_content_are_distinguished_in_the_same_line(self):
        self.assertIsNone(resolve(MIXED_SQL, 3, 3, "c.title <> 'c.status = ''OPEN'''")[1])
        for code in ["c.status = 'OPEN'", "c.status = ''OPEN''"]:
            with self.subTest(code=code):
                self.assertIn('no aparece como código', resolve(MIXED_SQL, 3, 3, code)[1])
        # Un literal solo no es una expresión ejecutable.
        self.assertIn('no contiene código ejecutable', resolve(MIXED_SQL, 3, 3, "'c.status = ''OPEN'''")[1])

    def test_comments_on_the_same_line_or_across_lines_are_not_code(self):
        self.assertIn('no aparece como código', resolve(MIXED_SQL, 3, 3, "c.status = 'CLOSED'")[1])
        # La línea 5 sola parecería código, pero está dentro de un comentario de bloque.
        self.assertIn('sin código SQL', resolve(MIXED_SQL, 5, 5, "c.status = 'OPEN'")[1])
        self.assertIn('sin código SQL', resolve(MIXED_SQL, 4, 6, "c.status = 'OPEN'")[1])
        self.assertIn('no aparece como código', resolve(MIXED_SQL, 3, 6, "c.status = 'OPEN'")[1])
        # Y la línea 8 está dentro de un literal de varias líneas.
        self.assertIn('sin código SQL', resolve(MIXED_SQL, 8, 8, "c.status = 'OPEN'")[1])
        self.assertIn('no aparece como código', resolve(MIXED_SQL, 7, 9, "c.status = ''OPEN''")[1])

    def test_expression_must_be_inside_the_cited_lines(self):
        # Modo estricto (revisión 16): con normalización, una coincidencia única se relocaliza.
        self.assertIn('no aparece como código', vm.resolve_sql_refs(
            [ref(MIXED_SQL, 1, 1, "c.priority = 'HIGH'")], MIXED_SQL, normalize=False)[1])

    def test_stale_reference_with_valid_code_is_rejected(self):
        fragments, error = vm.resolve_sql_refs([ref(CAND_1, 2, 2, "WHEN c.assigned_agent_id IS NULL")], ADMITTED)
        self.assertIsNone(fragments)
        self.assertIn('otro candidato', error)

    def test_recorded_copy_without_the_parenthesis_is_still_rejected(self):
        """La literalidad no se flexibiliza: la cita registrada, aunque apunte
        a las líneas correctas, no es la expresión del candidato."""
        good = vm.SQLLineRef(**sql_refs(CAND_2, LINES_INTENT)[0])
        self.assertIsNone(vm.resolve_sql_refs([good], CAND_2)[1])
        recorded = good.model_copy(update={'code': "END > INTERVAL '8 hours'"})
        self.assertIn('no aparece como código', vm.resolve_sql_refs([recorded], CAND_2)[1])

    def test_non_literal_citation_on_an_admitted_sql_is_still_rejected(self):
        """Recorrido completo (prueba de la revisión 6, conservada): la copia
        sin paréntesis sigue rechazándose y agota la única reparación."""
        # Revisión 17 (B1): sla_rule ya no se revisa en la revisión de criterios (la
        # acredita la revisión documental); la garantía sobre las citas de esta
        # revisión se prueba con un criterio de usuario (priority).
        copied = copy.deepcopy(REVIEW_ADMITTED)
        copied['checks'][1]['sql_fragments'] = ["WHERE c.priority = 'high'"]  # copia no literal
        result, database, _, log, _, _ = recorded_path(ADMITTED, ADMITTED, [copied, copied])
        self.assertIsInstance(result, ValueError)
        database.assert_not_called()
        failed = failed_line(log)
        self.assertIn('Evidencia del revisor: priority: evidencia SQL no verificable', failed)
        self.assertNotIn('Estructura:', failed)

    def test_test_helper_never_turns_an_invalid_citation_into_a_valid_reference(self):
        invalid = {MIXED_SQL: ["c.status = 'OPEN'", "c.status = 'CLOSED'", 'WHERE c.priority = 1', ''],
                   CAND_2: ["END > INTERVAL '8 hours'", "c.status = 'RESOLVED'"]}
        for sql, fragments in invalid.items():
            for fragment in fragments:
                with self.subTest(fragment=fragment):
                    item = sql_refs(sql, fragment)[0]
                    self.assertEqual(item['candidate_id'], vm.sql_candidate(sql)['sql_candidate_id'])
                    self.assertEqual(item['code'], fragment)
                    self.assertIsNotNone(vm.resolve_sql_refs([vm.SQLLineRef(**item)], sql)[1])
        for fragment in ["c.priority = 'HIGH'", "c.title <> 'c.status = ''OPEN'''"]:
            with self.subTest(fragment=fragment):
                item = sql_refs(MIXED_SQL, fragment)[0]
                self.assertIsNone(vm.resolve_sql_refs([vm.SQLLineRef(**item)], MIXED_SQL)[1])

    def test_literal_presented_as_code_fails_the_full_review(self):
        literal_sql = ADMITTED + "\n-- c.priority = 'HIGH'"
        review = copy.deepcopy(REVIEW_ADMITTED)
        review['checks'][1]['sql_lines'] = [ref(literal_sql, len(literal_sql.split('\n')) - 1,
                                                len(literal_sql.split('\n')), "c.priority = 'LOW'").model_dump()]
        del review['checks'][1]['sql_fragments']
        result, database, _, log, _, _ = recorded_path(literal_sql, literal_sql, [review, review])
        self.assertIsInstance(result, ValueError)
        database.assert_not_called()
        self.assertIn('Evidencia del revisor: priority: evidencia SQL no verificable', failed_line(log))


class SLAEvidenceRejectionsKeptTests(unittest.TestCase):
    """Se conservan los rechazos de citas inventadas, de ampliaciones y de cobertura."""

    def test_invented_citation_is_rejected(self):
        # Revisión 17 (B1): sla_rule ya no se revisa en la revisión de criterios (la
        # acredita la revisión documental); la garantía sobre las citas de esta
        # revisión se prueba con un criterio de usuario (priority).
        invented = copy.deepcopy(REVIEW_ADMITTED)
        invented['checks'][1]['sql_fragments'] = ["c.status = 'RESOLVED'"]
        result, database, _, log, _, _ = recorded_path(ADMITTED, ADMITTED, [invented, invented])
        self.assertIsInstance(result, ValueError)
        database.assert_not_called()
        # Se rechaza por su motivo real: la expresión no existe como código.
        self.assertIn('priority: evidencia SQL no verificable (la expresión citada no aparece como código',
                      failed_line(log))

    def test_documentary_amplification_is_rejected_even_with_valid_references(self):
        result, database, _, log, _, _ = recorded_path(CAND_2, CAND_2, [REVIEW_2_LINES, REVIEW_2_LINES])
        self.assertIsInstance(result, ValueError)
        database.assert_not_called()
        failed = failed_line(log)
        self.assertIn('alternativa residual', failed)
        self.assertNotIn('Evidencia del revisor', failed)

    def test_valid_reference_is_not_semantic_support(self):
        # Revisión 17 (B1): sla_rule ya no se revisa en la revisión de criterios (la
        # acredita la revisión documental); la garantía sobre las citas de esta
        # revisión se prueba con un criterio de usuario (priority).
        uncovered = copy.deepcopy(REVIEW_ADMITTED)
        uncovered['checks'][1]['covered'] = False
        result, database, _, log, _, _ = recorded_path(ADMITTED, ADMITTED, [uncovered, uncovered])
        self.assertIsInstance(result, ValueError)
        database.assert_not_called()
        self.assertIn('priority: no se acreditó el criterio obligatorio', failed_line(log))
        # Un rechazo grabado de sla_rule en esta revisión se conserva (M17): sigue bloqueando.
        rejected = copy.deepcopy(REVIEW_ADMITTED)
        rejected['checks'][2]['covered'] = False
        result, database, _, log, _, _ = recorded_path(ADMITTED, ADMITTED, [rejected, rejected])
        self.assertIsInstance(result, ValueError)
        database.assert_not_called()
        self.assertIn('Criterios desconocidos: sla_rule', failed_line(log))


if __name__ == '__main__':
    unittest.main(verbosity=2)
