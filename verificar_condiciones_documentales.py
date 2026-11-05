"""E6, revisión 13: condiciones documentales (P1), referencias documentales
(P2), referencias SQL contiguas (P3), defectos completos en la única
reparación (P4a) y zona horaria como condición extraída (P5).

Revisores simulados; validadores de producción. Las clasificaciones de las
unidades documentales se construyen EXPLÍCITAMENTE en cada prueba (no las
completa ningún helper). Fragmentos: los tres fragmentos v6 indexados de
«Cobalto - Gestión de SLA» (revision_12/publicacion_sla/indice.json).
"""
from verificar_orden_interpretacion import *  # noqa: F401,F403

import contextlib
import copy
import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import backend.app.services.sql_semantic_validator_service as vm
import backend.app.services.sql_service as sm
from backend.app.models.sql_models import SQLGenerationResult
from backend.app.services.documentary_reference_service import (
    DocumentRef, documentary_fragments, resolve_document_refs, units,
)
from soporte_citas_sql import document_ref, sql_refs
from soporte_citas_sql import validating, with_unit_classification  # revisión 16 (M16)
from backend.app.services.documentary_rule_check_service import CHECK_PROMPT as CHECK_PROMPT_R18  # revisión 18

INDEX = json.loads(Path('docs/revisiones/ETIQUETAS_SALIDA/revision_12/publicacion_sla/indice.json')
                   .read_text(encoding='utf-8'))['chunk_texts']
V6_DEPENDENCY = json.dumps([{"step_id": "step_1", "tool": "rag_search", "status": "success", "result": [
    {"chunk_id": key, "version": 6, "text": INDEX[key]} for key in
    ('confluence_524330_0000', 'confluence_524330_0001', 'confluence_524330_0002')]}], ensure_ascii=False)
FRAGMENTS = documentary_fragments([], V6_DEPENDENCY)
F0, F1, F2 = FRAGMENTS
CORRECTED = (Path('docs/revisiones/ETIQUETAS_SALIDA/revision_13/herramientas/corregido_v6.sql')
             .read_text(encoding='utf-8').rstrip('\n'))
# Candidatos de la ejecución real c7e2c0b7f2df (revision_13/herramientas).
_BODY = ("  COUNT(*) AS case_count\nFROM support.cases c\nLEFT JOIN support.agents a\n  ON a.agent_id = "
         "c.assigned_agent_id\nWHERE c.priority = 'HIGH'\n  AND c.status IN ('OPEN', 'IN_PROGRESS', 'CLOSED')\n"
         "  AND (\n    CASE\n      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM "
         "(CURRENT_TIMESTAMP - c.created_at)) / 3600.0\n      WHEN c.status = 'CLOSED' AND c.closed_at IS NOT NULL "
         "THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0\n      ELSE NULL\n    END\n  ) > 8\n"
         "GROUP BY c.assigned_agent_id, a.agent_name\n")
_LABEL = "SELECT\n  CASE\n    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'\n    ELSE a.agent_name\n  END AS "
RECORDED_1 = _LABEL + "agent_name,\n" + _BODY + "ORDER BY agent_name;"
RECORDED_2 = _LABEL + "agent_name_label,\n" + _BODY + "ORDER BY a.agent_name ASC NULLS FIRST;"


def line_ref(sql, line):
    """Referencia a una línea completa del candidato (código contiguo)."""
    return {"candidate_id": vm.sql_candidate(sql)['sql_candidate_id'], "line_from": line, "line_to": line,
            "code": sql.split('\n')[line - 1].strip()}


# Elementos del cálculo y la línea que los implementa en cada candidato
# (None: el candidato no lo implementa).
IMPLEMENTATION = {
    CORRECTED: {'open_elapsed': 15, 'closed_elapsed': 20, 'threshold': 23, 'residual': 21, 'open_not_future': 14,
                'closed_order': 17, 'closed_not_future': 18, 'created_not_future': 19, 'utc': 15,
                'reference_instant': 15, 'closed_needs_date': 17, 'open_needs_date': 14},
    RECORDED_2: {'open_elapsed': 14, 'closed_elapsed': 15, 'threshold': 18, 'residual': 16, 'open_not_future': 18,
                 'closed_order': 18, 'closed_not_future': None, 'created_not_future': None, 'utc': None,
                 'reference_instant': 14, 'closed_needs_date': 15, 'open_needs_date': 14},
}
IMPLEMENTATION[RECORDED_1] = IMPLEMENTATION[RECORDED_2]  # mismas líneas; solo cambia el alias
for _sql, _lines in list(IMPLEMENTATION.items()):  # revisión 16: filas de la tabla de niveles
    _lines.setdefault('priority_high', next(n for n, text in enumerate(_sql.splitlines(), 1)
                                            if "priority = 'HIGH'" in text))
    _lines.setdefault('target_high', _lines['threshold'])

# Clasificación explícita de CADA unidad de los fragmentos 0001 y 0002:
# (fragmento, desde, hasta, aspecto o None si no es condición, elemento).
CLASSIFICATION = [
    (F1, 1, 1, 'branches', 'open_elapsed'), (F1, 2, 2, 'branches', 'open_elapsed'),
    (F1, 3, 3, 'branches', 'closed_elapsed'), (F1, 4, 4, 'branches', 'threshold'),
    (F1, 5, 5, 'branches', 'threshold'), (F1, 6, 6, None, None),
    (F1, 7, 7, 'calculation', 'closed_elapsed'), (F1, 8, 8, 'missing_data', 'residual'),
    (F1, 9, 9, 'calculation', 'threshold'), (F1, 10, 11, None, None),
    (F1, 12, 12, 'calculation', 'reference_instant'), (F1, 13, 13, 'calculation', 'reference_instant'),
    (F1, 14, 14, None, None), (F1, 15, 15, 'calculation', 'utc'), (F1, 16, 16, 'calculation', 'reference_instant'),
    (F1, 17, 17, None, None), (F1, 18, 18, 'missing_data', 'open_needs_date'),
    (F1, 19, 19, 'missing_data', 'closed_needs_date'), (F1, 20, 20, 'missing_data', 'residual'),
    (F1, 21, 21, None, None), (F1, 22, 22, 'branches', 'open_elapsed'), (F1, 23, 23, 'branches', 'open_elapsed'),
    (F1, 24, 24, None, None), (F1, 25, 25, 'inconsistent_data', 'residual'),
    (F1, 26, 26, 'inconsistent_data', 'closed_order'), (F1, 27, 27, 'inconsistent_data', 'closed_order'),
    (F1, 28, 28, 'inconsistent_data', 'open_not_future'), (F1, 29, 29, 'inconsistent_data', 'closed_not_future'),
    (F1, 30, 30, 'inconsistent_data', 'created_not_future'), (F1, 31, 32, None, None),
    (F2, 1, 1, 'inconsistent_data', 'closed_order'), (F2, 7, 8, None, None),
    (F2, 9, 10, 'default_behavior', 'residual'), (F2, 11, 11, None, None),
    (F2, 12, 12, 'calculation', 'closed_elapsed'), (F2, 13, 13, 'calculation', 'threshold'),
    (F2, 14, 14, None, None), (F2, 15, 16, 'calculation', 'closed_elapsed'), (F2, 17, 17, None, None),
    (F2, 18, 19, 'default_behavior', 'residual'),
]
# Unidades de 0002 con el mismo texto exacto que unidades de 0001 ya
# clasificadas (2-6): cubiertas por ese mismo texto.
# Revisión 16: el esquema exige clasificar también 0000 (tabla de niveles).
# Clasificación explícita; 'NA': rama de otra prioridad (not_applicable).
CLASSIFICATION_0000 = [
    (F0, 1, 2, None, None), (F0, 3, 3, 'branches', 'priority_high'), (F0, 4, 7, 'branches', 'NA'),
    (F0, 8, 11, 'branches', 'target_high'), (F0, 12, 20, 'branches', 'NA'),
]
FULL_CLASSIFICATION = CLASSIFICATION_0000 + CLASSIFICATION


def ref(fragment, start, end):
    return {"fragment_id": fragment['fragment_id'], "fragment_hash": fragment['fragment_hash'],
            "sentence_from": start, "sentence_to": end}


def classification(sql, classification=None):
    classification = FULL_CLASSIFICATION if classification is None else classification
    lines = IMPLEMENTATION[sql]
    conditions, non_conditions = [], []
    for fragment, start, end, aspect, element in classification:
        if aspect is None:
            non_conditions.append(ref(fragment, start, end))
            continue
        if element == 'NA':
            conditions.append({"document_ref": ref(fragment, start, end), "aspect": aspect,
                               "status": "not_applicable", "sql_lines": [],
                               "reason": "Rama de otra prioridad: la selección es HIGH."})
            continue
        line = lines[element]
        # Revisión 17 (opción 2): una negación cita el código examinado; aquí, la comparación
        # con el umbral, donde se aplica el SLA en el candidato.
        conditions.append({"document_ref": ref(fragment, start, end), "aspect": aspect,
                           "status": "implemented" if line else "not_implemented",
                           "sql_lines": [line_ref(sql, line or lines['threshold'])], "reason": "simulado"})
    return conditions, non_conditions


def operation_reply(sql, conditions=None, non_conditions=None, recorded_verdict=False):
    """Revisión de operación con citas válidas. recorded_verdict reproduce el
    veredicto registrado (todos los aspectos verified, sin condiciones)."""
    lines = IMPLEMENTATION[sql]
    if conditions is None and not recorded_verdict:
        conditions, non_conditions = classification(sql)
    formula = {aspect: {"aspect": aspect, "assessment": "verified", "reason": "simulado",
                        "document_refs": [ref(F1, 1, 5)], "sql_lines": [line_ref(sql, lines['threshold'])]}
               for aspect in ('branches', 'default_behavior', 'missing_data', 'inconsistent_data')}
    group_line = next(n for n, text in enumerate(sql.split('\n'), 1) if text.startswith('GROUP BY'))
    return {"valid": True, "errors": [], "issues": [], "grouping_kind": "entity",
            "entity_grouping_checks": [{"entity": "support.agents",
                                        "identity_columns": ["support.cases.assigned_agent_id"],
                                        "identity_sql_lines": [line_ref(sql, group_line)], "preserved": True,
                                        "reason": "simulado"}],
            "documentary_applicability_checks": [{
                "key": "sla_rule", "valid": True, "reason": "simulado", "mode": "selection",
                "document_refs": [document_ref(FRAGMENTS, "Prioridad: HIGH"),
                                  document_ref(FRAGMENTS, "SLA objetivo: 8 horas")],
                "sql_lines": [line_ref(sql, 10)], "applicability_columns": ["support.cases.priority"],
                "selection_criterion_keys": ["priority"], "formula_checks": list(formula.values()),
                "conditions": [] if recorded_verdict else conditions,
                "non_condition_refs": [] if recorded_verdict else non_conditions}]}


def criteria_reply(sql):
    return {"checks": [
        {"key": "population", "covered": True, "reason": "simulado", "sql_lines": [line_ref(sql, 7)]},
        {"key": "priority", "covered": True, "reason": "simulado", "sql_lines": [line_ref(sql, 10)]},
        {"key": "sla_rule", "covered": True, "reason": "simulado",
         "sql_lines": [line_ref(sql, IMPLEMENTATION[sql]['threshold'])]}]}


def review(sql, reply):
    reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(
        side_effect=lambda **kwargs: SimpleNamespace(output_parsed=validating(kwargs['text_format'], kwargs).model_validate(reply))))))
    log, error = io.StringIO(), None
    with contextlib.redirect_stdout(log):
        try:
            vm.validate_sql_operation(reviewer, QUESTION, DOC_SCOPE, SCHEMA, sql, [], 'cobalto',
                                      dependency_context=V6_DEPENDENCY)
        except ValueError as exc:
            error = str(exc)
    logged = [json.loads(line.split('] ', 1)[1]) for line in log.getvalue().splitlines()
              if line.startswith('[SQL DOCUMENTARY CONDITIONS]')]
    return error, logged


class DocumentaryConditionTests(unittest.TestCase):
    """P1 y P5: condiciones desglosadas, cobertura del texto y zona horaria."""

    @unittest.skip("ARCHIVADA (revisión 18): cobertura de texto por unidades de fragmento y su registro [SQL DOCUMENTARY CONDITIONS] retirados; sustituta: ReglasExtractionValidationTests")
    def test_corrected_sql_with_complete_explicit_classification_is_accepted(self):
        self.assertIsNone(vm.assert_documentary_case_residuals(CORRECTED))
        error, [logged] = review(CORRECTED, operation_reply(CORRECTED))
        self.assertIsNone(error)
        # Revisión 17: lista por unidad; cobertura completa por esquema y sin unidades
        # pendientes. Garantías separadas: la corrección de las decisiones no se demuestra.
        self.assertEqual(logged['contract'], 'unit_checklist')
        self.assertEqual(logged['guarantees']['unit_coverage'], 'completa por esquema')
        self.assertEqual((logged['units']['not_implemented'], logged['units']['undetermined']), (0, 0))
        self.assertEqual(logged['fragments'],
                         ['confluence_524330_0000', 'confluence_524330_0001', 'confluence_524330_0002'])
        self.assertTrue(logged['guarantees']['decision_correctness'].startswith('not_demonstrated'))
        self.assertIn('corrección semántica no demostrada', logged['guarantees']['implementation'])

    @unittest.skip("ARCHIVADA (revisión 18): registro [SQL DOCUMENTARY CONDITIONS] del contrato por unidad retirado; sustituta: ReglasDecideTests")
    def test_recorded_candidate_is_rejected_even_with_valid_citations(self):
        # 1) Veredicto registrado (todo verified), ahora con citas válidas: no basta.
        # Revisión 17: sin desglose, cada unidad queda sin decisión (M17: undetermined) y bloquea.
        error, _ = review(RECORDED_2, operation_reply(RECORDED_2, recorded_verdict=True))
        self.assertIn('Condición documental indeterminada para sla_rule', error)
        self.assertIn('omitida en la salida original', error)
        # 2) Clasificación completa y veraz: las condiciones no implementadas bloquean.
        error, [logged] = review(RECORDED_2, operation_reply(RECORDED_2))
        # Revisión 17: los mensajes son por unidad (sin aspecto); las unidades contiguas se agrupan.
        self.assertIn('Condición documental no implementada para sla_rule: «en un caso cerrado, '
                      'la fecha de cierre es posterior al instante de referencia; en un caso cerrado, '
                      'la fecha de creación es posterior al instante de referencia.»', error)
        self.assertEqual(logged['units']['undetermined'], 0)

    def test_time_zone_is_checked_as_an_extracted_condition(self):
        # P5: la regla de zona es una condición más; sin código que la aplique, bloquea.
        error, _ = review(RECORDED_2, operation_reply(RECORDED_2))
        self.assertIn('Condición documental no implementada para sla_rule: «La fecha de creación y la '
                      'fecha de cierre registradas se interpretan en UTC.»', error)
        # Si el revisor la declara indeterminada, también bloquea.
        conditions, non_conditions = classification(CORRECTED)
        zone = next(c for c in conditions if c['document_ref']['sentence_from'] == 15
                    and c['document_ref']['fragment_id'] == F1['fragment_id'])
        zone.update(status='undetermined', sql_lines=[])
        error, _ = review(CORRECTED, operation_reply(CORRECTED, conditions, non_conditions))
        self.assertIn('Condición documental indeterminada para sla_rule: «La fecha de creación', error)

    @unittest.skip("ARCHIVADA (revisión 18): cobertura de texto por unidades de fragmento retirada; omisiones medidas por E1; sustituta: ReglasExtractionMeaningTests")
    def test_omitting_a_condition_prevents_coverage(self):
        omitted = [item for item in FULL_CLASSIFICATION if not (item[0] is F1 and item[1] == 29)]
        conditions, non_conditions = classification(CORRECTED, omitted)
        error, [logged] = review(CORRECTED, operation_reply(CORRECTED, conditions, non_conditions))
        # La misma unidad está en los dos fragmentos solapados (0001:29 y 0002:4).
        # Revisión 17: con el esquema por unidad la omisión no existe; la migración
        # M17 la expresa como undetermined: sigue bloqueando, en las dos copias.
        self.assertIn('Condición documental indeterminada para sla_rule: «en un caso cerrado, la fecha de '
                      'cierre es posterior al instante de referencia;» (motivo del revisor: omitida en la salida '
                      'original)', error)
        self.assertEqual(logged['units']['undetermined'], 2)

    @unittest.skip("ARCHIVADA (revisión 18): cobertura de texto por unidades de fragmento retirada; la cobertura es de la extracción; sustituta: ReglasExtractionValidationTests")
    def test_coverage_is_not_extraction_exhaustiveness(self):
        # Límite: si el revisor clasifica una condición como no condición, la
        # cobertura del texto se cumple y el backend no puede detectarlo. El
        # candidato registrado pasaría: la exhaustividad depende del modelo.
        mislabelled = [(f, s, e, None, None) if element in ('closed_not_future', 'created_not_future', 'utc')
                       else (f, s, e, aspect, element) for f, s, e, aspect, element in FULL_CLASSIFICATION]
        conditions, non_conditions = classification(RECORDED_2, mislabelled)
        error, [logged] = review(RECORDED_2, operation_reply(RECORDED_2, conditions, non_conditions))
        self.assertIsNone(error)
        self.assertEqual(logged['units']['undetermined'], 0)
        self.assertTrue(logged['guarantees']['decision_correctness'].startswith('not_demonstrated'))

    def test_condition_statuses_and_evidence(self):
        conditions, non_conditions = classification(CORRECTED)
        cases = {
            # Revisión 17: misma garantía, mensajes del contrato por unidad (M17 conserva el bloqueo).
            'implemented_sin_sql': ({'sql_lines': []}, 'implementada sin sql_lines en la salida original'),
            'implemented_sql_ajeno': ({'sql_lines': [line_ref(RECORDED_2, 14)]},
                                      # Revisión 18: la evidencia es de cada regla.
                                      'implementada sin evidencia verificable para sla_rule'),
            'not_applicable_sin_motivo': ({'status': 'not_applicable', 'sql_lines': [], 'reason': ' '},
                                          'no aplicable sin motivo'),
            'referencia_obsoleta': ({'document_ref': {**conditions[0]['document_ref'], 'fragment_hash': 'doc-0000'}},
                                    'omitida en la salida original'),
        }
        for name, (change, expected) in cases.items():
            with self.subTest(name):
                changed = copy.deepcopy(conditions)
                changed[0].update(change)
                error, _ = review(CORRECTED, operation_reply(CORRECTED, changed, non_conditions))
                self.assertIn(expected, error)
        # not_applicable con motivo no bloquea.
        changed = copy.deepcopy(conditions)
        changed[0].update(status='not_applicable', sql_lines=[], reason='No aplica a esta selección.')
        self.assertIsNone(review(CORRECTED, operation_reply(CORRECTED, changed, non_conditions))[0])


class DocumentReferenceTests(unittest.TestCase):
    """P2: referencias ligadas al fragmento exacto recibido."""

    def test_reconstruction_is_the_exact_span(self):
        texts, error = resolve_document_refs([DocumentRef(**ref(F1, 26, 30))], FRAGMENTS)
        self.assertIsNone(error)
        start, end = units(F1['text'])[25][0], units(F1['text'])[29][1]
        self.assertEqual(texts, [F1['text'][start:end]])
        self.assertTrue(texts[0].startswith('el tiempo transcurrido calculado es negativo:'))

    def test_invalid_references_are_rejected(self):
        count = len(F1['units'])
        cases = {
            'ajena': ({**ref(F1, 1, 1), 'fragment_id': 'confluence_999_0000'}, 'ajeno'),
            'obsoleta': ({**ref(F1, 1, 1), 'fragment_hash': F2['fragment_hash']}, 'obsoleto o distinto'),
            'fuera_de_rango': (ref(F1, count, count + 1), 'fuera de rango'),
            'cero': (ref(F1, 0, 1), 'fuera de rango'),
            'invertida': (ref(F1, 5, 4), 'rango invertido'),
        }
        for name, (item, expected) in cases.items():
            with self.subTest(name):
                texts, error = resolve_document_refs([DocumentRef(**item)], FRAGMENTS)
                self.assertIsNone(texts)
                self.assertIn(expected, error)
        self.assertEqual(resolve_document_refs([], FRAGMENTS), (None, 'sin referencias documentales'))
        for bad in ('1', 1.0, None):
            with self.subTest(bad=bad), self.assertRaises(Exception):
                DocumentRef.model_validate({**ref(F1, 1, 1), 'sentence_from': bad})

    def test_previous_version_text_is_not_accepted(self):
        # La versión 5 del fragmento (otro texto) tiene otro hash.
        old = documentary_fragments([], R10['dependency_context'])[0]
        texts, error = resolve_document_refs([DocumentRef(**{**ref(F1, 1, 1), 'fragment_hash': old['fragment_hash']})],
                                             FRAGMENTS)
        self.assertIsNone(texts)
        self.assertIn('obsoleto', error)

    @unittest.skip("ARCHIVADA (revisión 18): la revisión de la operación ya no recibe fragmentos numerados; la comprobación recibe reglas; sustituta: ReglasCheckRequestTests")
    def test_reviewer_receives_numbered_fragments_and_no_quote_contract(self):
        captured = {}

        def parse(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(output_parsed=None)
        reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(
            parse=Mock(side_effect=parse))))
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            vm.validate_sql_operation(reviewer, QUESTION, DOC_SCOPE, SCHEMA, CORRECTED, [], 'cobalto',
                                      dependency_context=V6_DEPENDENCY)
        payload = json.loads(captured['input'][-1]['content'])
        rendered = {item['fragment_id']: item for item in payload['document_fragments']}
        self.assertEqual(rendered['confluence_524330_0001']['fragment_hash'], F1['fragment_hash'])
        self.assertEqual(rendered['confluence_524330_0001']['version'], 6)
        self.assertEqual(rendered['confluence_524330_0001']['sentences'][28],
                         [29, 'en un caso cerrado, la fecha de cierre es posterior al instante de referencia;'])
        developer = next(item['content'] for item in captured['input'] if item['role'] == 'developer')
        # Revisión 17: el revisor decide unidades numeradas; no copia ni cita texto documental.
        self.assertNotIn('document_quotes', developer)
        self.assertIn('units: decide CADA unidad numerada de CADA fragmento de document_fragments', developer)
        schema = json.dumps(captured['text_format'].model_json_schema())
        for field in ('document_quotes', 'document_refs', 'conditions', 'non_condition_refs', 'formula_checks'):
            self.assertNotIn(f'"{field}"', schema)
        for field in ('units', 'evidence', 'evidence_ids', F1['fragment_hash']):
            self.assertIn(field, schema)


class ContiguousSqlReferenceTests(unittest.TestCase):
    """P3: una referencia por fragmento contiguo; el resolvedor no une omisiones."""

    def test_non_contiguous_code_needs_one_reference_per_fragment(self):
        lines = CORRECTED.split('\n')
        skipping = {"candidate_id": vm.sql_candidate(CORRECTED)['sql_candidate_id'], "line_from": 13, "line_to": 15,
                    "code": lines[12].strip() + '\n' + lines[14].strip()}
        self.assertIn('no aparece como código', vm.resolve_sql_refs([vm.SQLLineRef(**skipping)], CORRECTED)[1])
        separate = [vm.SQLLineRef(**line_ref(CORRECTED, 13)), vm.SQLLineRef(**line_ref(CORRECTED, 15))]
        fragments, error = vm.resolve_sql_refs(separate, CORRECTED)
        self.assertIsNone(error)
        self.assertEqual(len(fragments), 2)
        # El candidato no se altera: cada fragmento es su línea exacta.
        self.assertEqual(fragments, [lines[12].strip(), lines[14].strip()])

    def test_reviewer_instruction_on_contiguity(self):
        captured = {}

        def parse(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(output_parsed=None)
        reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(
            parse=Mock(side_effect=parse))))
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            vm.validate_sql_operation(reviewer, QUESTION, DOC_SCOPE, SCHEMA, CORRECTED, [], 'cobalto',
                                      dependency_context=V6_DEPENDENCY)
        developer = next(item['content'] for item in captured['input'] if item['role'] == 'developer')
        self.assertIn('code debe ser contiguo: si no lo es, da una referencia por fragmento contiguo', CHECK_PROMPT_R18)


def single_repair_path(first_sql, repaired_sql, repaired_conditions=None):
    """SQLService.ask real: el primer candidato (rechazado por la barrera) recibe
    la revisión documental; la única reparación devuelve repaired_sql."""
    def generation(sql):
        result = SQLGenerationResult(answerable=True, sql=sql, structured_query=None,
                                     tables_used=['support.cases', 'support.agents'], explanation='SLA por agente')
        object.__setattr__(result, '_requires_full_sql', True)
        return result

    def parse(**kwargs):
        sql = json.loads(kwargs['input'][-1]['content'])['sql']
        if kwargs['text_format'] is vm.SQLCriteriaReview:
            return SimpleNamespace(output_parsed=validating(vm.SQLCriteriaReview, kwargs).model_validate(criteria_reply(sql)))
        reply = operation_reply(sql, *(repaired_conditions if sql == repaired_sql and repaired_conditions else ()))
        return SimpleNamespace(output_parsed=validating(kwargs['text_format'], kwargs).model_validate(reply))
    client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
    service = sm.SQLService.__new__(sm.SQLService)
    service.text_to_sql = SimpleNamespace(model='mock', client=client, generate=Mock(return_value=generation(first_sql)),
                                          repair=Mock(return_value=generation(repaired_sql)))
    question = QUESTION + "\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\nx\n" + json.dumps(DOC_SCOPE)
    log = io.StringIO()
    with patch.object(sm, 'validate_sql'), patch.object(vm, 'build_sql_context', return_value='Texto'), \
            patch.object(vm, 'get_domain_schema', return_value=SCHEMA), \
            patch.object(sm, 'execute_read_only_sql', side_effect=lambda sql, domain: {
                'columns': ['agente', 'case_count'], 'rows': [], 'row_count': 0, 'returned_row_count': 0,
                'total_row_count': 0, 'truncated': False, 'tables_used': []}) as database, \
            contextlib.redirect_stdout(log):
        try:
            result = service.ask(question, 'cobalto', dependency_context=V6_DEPENDENCY)
        except ValueError as exc:
            result = exc
    formats = [call.kwargs['text_format'] for call in client.responses.parse.call_args_list]
    return result, database, service, formats


class SingleRepairDefectsTests(unittest.TestCase):
    """P4a: la única reparación recibe el defecto estructural y las condiciones
    documentales incumplidas; mismas llamadas; nada se ejecuta sin superarlo todo."""

    def test_repair_receives_structural_and_documentary_defects(self):
        result, database, service, formats = single_repair_path(RECORDED_1, CORRECTED)
        self.assertNotIsInstance(result, Exception, result)
        service.text_to_sql.repair.assert_called_once()
        sent = service.text_to_sql.repair.call_args.kwargs['database_error']
        self.assertIn('Estructura: Cobertura estructural no acreditada', sent)
        self.assertIn('su alias agent_name aparece sin cualificar', sent)
        for text in ('en un caso cerrado, la fecha de cierre es posterior al instante de referencia;',
                     'en un caso cerrado, la fecha de creación es posterior al instante de referencia.',
                     'La fecha de creación y la fecha de cierre registradas se interpretan en UTC.'):
            self.assertIn('Condición documental no implementada para sla_rule: ', sent)
            self.assertIn(text, sent)
        # Primera llamada: revisión documental (no la de criterios). Total: 3, como antes.
        self.assertEqual([getattr(f, '__name__', f) for f in formats],
                         ['SQLOperationReview', 'SQLCriteriaReview',
                          'SQLOperationReview'])
        database.assert_called_once()
        self.assertEqual(database.call_args.kwargs['sql'], CORRECTED)

    def test_repaired_candidate_with_an_unmet_condition_is_not_executed(self):
        conditions, non_conditions = classification(CORRECTED)
        conditions[0].update(status='not_implemented', sql_lines=[])
        result, database, service, formats = single_repair_path(RECORDED_1, CORRECTED, (conditions, non_conditions))
        self.assertIsInstance(result, ValueError)
        service.text_to_sql.repair.assert_called_once()
        database.assert_not_called()
        self.assertEqual(len(formats), 3)

    def test_repaired_candidate_rejected_by_the_barrier_is_not_executed(self):
        result, database, service, formats = single_repair_path(RECORDED_1, RECORDED_1)
        self.assertIsInstance(result, ValueError)
        database.assert_not_called()
        service.text_to_sql.repair.assert_called_once()
        self.assertEqual(len(formats), 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
