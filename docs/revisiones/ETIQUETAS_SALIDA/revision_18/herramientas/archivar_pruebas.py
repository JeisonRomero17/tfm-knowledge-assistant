"""Archiva en su sitio (unittest.skip con motivo) las pruebas que solo prueban el contrato retirado en la
revisión 18. No borra código: la prueba sigue en su suite, visible como «skipped» con el motivo y la
prueba nueva que cubre el comportamiento sustituto, si lo hay. Idempotente.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\ETIQUETAS_SALIDA\\revision_18\\herramientas\\archivar_pruebas.py
"""
import json
from pathlib import Path

PREFIX = 'ARCHIVADA (revisión 18): '
# (archivo, prueba, motivo, sustituta o '—')
ARCHIVE = [
    ('verificar_cobertura_formulas.py', 'test_formula_checks_are_required_in_strict_sdk_contract',
     'esquema por unidad de fragmento (UnitsFragment) retirado', 'ReglasCheckFormatTests'),
    ('verificar_cobertura_formulas.py', 'test_missing_duplicate_or_partial_aspects_block_approval',
     'comprobaciones documentales duplicadas u omitidas: imposibles con el formato cerrado por regla',
     'ReglasCheckFormatTests'),
    ('verificar_condiciones_documentales.py', 'test_reviewer_receives_numbered_fragments_and_no_quote_contract',
     'la revisión de la operación ya no recibe fragmentos numerados; la comprobación recibe reglas',
     'ReglasCheckRequestTests'),
    ('verificar_condiciones_documentales.py', 'test_corrected_sql_with_complete_explicit_classification_is_accepted',
     'cobertura de texto por unidades de fragmento y su registro [SQL DOCUMENTARY CONDITIONS] retirados',
     'ReglasExtractionValidationTests'),
    ('verificar_condiciones_documentales.py', 'test_coverage_is_not_extraction_exhaustiveness',
     'cobertura de texto por unidades de fragmento retirada; la cobertura es de la extracción',
     'ReglasExtractionValidationTests'),
    ('verificar_condiciones_documentales.py', 'test_omitting_a_condition_prevents_coverage',
     'cobertura de texto por unidades de fragmento retirada; omisiones medidas por E1',
     'ReglasExtractionMeaningTests'),
    ('verificar_condiciones_documentales.py', 'test_recorded_candidate_is_rejected_even_with_valid_citations',
     'registro [SQL DOCUMENTARY CONDITIONS] del contrato por unidad retirado', 'ReglasDecideTests'),
    ('verificar_piloto_revision16.py', 'test_recorded_review_is_rejected_by_its_own_incoherence',
     'incoherencia entre clasificación de unidades y veredicto: contrato por unidad retirado', 'ReglasDecideTests'),
    ('verificar_piloto_revision16.py', 'test_schema_asks_for_evidence_before_the_verdict',
     'orden de propiedades del contrato documental de la operación retirado', 'ReglasCheckFormatTests'),
    ('verificar_piloto_revision16.py', 'test_schema_requires_a_decision_for_every_unit_of_every_fragment',
     'lista de decisiones por unidad retirada; una decisión por regla', 'ReglasCheckFormatTests'),
    ('verificar_piloto_revision16.py', 'test_old_contract_fields_are_not_in_the_review_schema',
     'la revisión de la operación ya no tiene parte documental', 'ReglasOperationContractTests'),
    ('verificar_piloto_revision16.py', 'test_each_defect_blocks_on_its_side',
     '_documentary_rule_errors retirado', 'ReglasDecideTests'),
    ('verificar_piloto_revision16.py', 'test_invalid_evidence_blocks_even_when_units_cite_it',
     'evidencia compartida por id retirada; cada regla cita su código', 'ReglasDecideTests'),
    ('verificar_piloto_revision16.py', 'test_prior_applicability_does_not_prove_the_sql',
     '_documentary_rule_errors retirado', 'ReglasPriorApplicabilityTests'),
    ('verificar_piloto_revision16.py', 'test_where_the_sla_rule_is_now_verified',
     'una comprobación por criterio en la operación retirada; comprobación por regla obligatoria',
     'ReglasValidatorIntegrationTests'),
    ('verificar_piloto_revision16.py', 'test_ineligible_or_inactive_keys_do_not_accredit_the_selection',
     '_documentary_rule_errors retirado', 'ReglasPriorApplicabilityTests'),
    ('verificar_piloto_revision16.py', 'test_valid_selection_key_is_accepted',
     '_documentary_rule_errors retirado', 'ReglasPriorApplicabilityTests'),
    ('verificar_piloto_revision16.py', 'test_production_path_blocks_a_prior_with_an_inactive_key',
     'construía la revisión con DocumentaryEvidence (retirado)', 'ReglasPriorApplicabilityTests'),
    ('verificar_reconstruccion_0d0961024c71.py', 'test_no_overlap_across_pages_or_below_the_minimum',
     'cobertura posicional entre fragmentos (uncovered_units) retirada; la estructura de página no tiene copias',
     'ReglasStructureTests'),
    ('verificar_reconstruccion_0d0961024c71.py', 'test_overlap_is_positional_and_directional',
     'cobertura posicional entre fragmentos retirada', 'ReglasStructureTests'),
    ('verificar_reconstruccion_0d0961024c71.py', 'test_repeated_table_labels_are_not_covered_by_equal_text',
     'cobertura posicional entre fragmentos retirada; filas de tabla con su contexto', 'ReglasStructureTests'),
    ('verificar_reconstruccion_0d0961024c71.py', 'test_invalid_applicability_still_checks_and_logs_conditions',
     'registro [SQL DOCUMENTARY CONDITIONS] retirado', 'ReglasValidatorIntegrationTests'),
    ('verificar_revision_documental_coherente.py', 'test_row_mode_cannot_contain_population_or_self_keys',
     'modo declarado por la revisión de la operación (sin revisión de predicados) retirado',
     'ReglasPriorApplicabilityTests'),
    ('verificar_revision_documental_coherente.py', 'test_selection_mode_unavailable_without_independent_filter',
     'modo declarado por la revisión de la operación retirado', 'ReglasPriorApplicabilityTests'),
    ('verificar_revision_documental_coherente.py', 'test_strict_sdk_schema_supports_mode_variants',
     'variantes de modo en el esquema de la operación retiradas', 'ReglasCheckFormatTests'),
    ('verificar_revision_documental_coherente.py', 'test_universal_cannot_contain_attribute_dependencies',
     'modo declarado por la revisión de la operación retirado', 'ReglasPriorApplicabilityTests'),
    ('verificar_aplicabilidad_documental.py', 'test_applicability_contract_is_required_by_strict_sdk_schema',
     'contrato de aplicabilidad en el esquema de la operación retirado', 'ReglasCheckFormatTests'),
    ('verificar_aplicabilidad_documental.py', 'test_missing_duplicate_or_wrong_criterion_checks_are_rejected',
     'comprobaciones por criterio duplicadas u omitidas: imposibles con el formato cerrado', 'ReglasCheckFormatTests'),
    ('verificar_sin_criterios_documentales.py', 'test_empty_list_is_required_by_strict_sdk_schema',
     'campo documentary_rule_checks retirado de la operación', 'ReglasOperationContractTests'),
    ('verificar_sin_criterios_documentales.py', 'test_format_is_per_request_and_does_not_mutate_global_model',
     'formato documental por petición de la operación retirado', 'ReglasOperationContractTests'),
    ('verificar_sin_criterios_documentales.py', 'test_forged_check_still_rejected_if_provider_contract_is_bypassed',
     'DocumentaryRuleCheck retirado', 'ReglasOperationContractTests'),
    ('verificar_sin_criterios_documentales.py', 'test_current_documentary_criteria_still_require_their_checks',
     'una comprobación por criterio retirada; la comprobación por regla es obligatoria',
     'ReglasValidatorIntegrationTests'),
    ('verificar_revision_predicados_sla.py', 'test_operation_review_variants_keep_the_column_description',
     'variantes de la operación con applicability_columns retiradas', 'ReglasOperationContractTests'),
    ('verificar_reparacion_reglas_condicionales.py',
     'test_documentary_review_contract_only_accepts_documentary_keys_and_qualified_columns',
     'contrato documental de la operación retirado', 'ReglasOperationContractTests'),
    ('verificar_retiro_ausente_y_prueba_documental.py', 'test_claimed_governing_column_absent_in_sql_is_rejected',
     'columna de aplicabilidad declarada por la operación (sin revisión de predicados) retirada',
     'ReglasPriorApplicabilityTests'),
    ('verificar_retiro_ausente_y_prueba_documental.py', 'test_column_name_in_literal_is_not_a_column_reference',
     'columna de aplicabilidad declarada por la operación retirada', 'ReglasPriorApplicabilityTests'),
    ('verificar_retiro_ausente_y_prueba_documental.py', 'test_selection_proof_cannot_use_removed_criterion',
     'selección declarada por la operación retirada', 'ReglasPriorApplicabilityTests'),
]


def main():
    done = []
    for name, test, reason, substitute in ARCHIVE:
        path = Path(name)
        raw = path.read_bytes().decode('utf-8')
        crlf = '\r\n' in raw
        text = raw.replace('\r\n', '\n')
        marker = f'    def {test}('
        assert text.count(marker) == 1, (name, test, text.count(marker))
        decorator = (f'    @unittest.skip({json.dumps(PREFIX + reason + "; sustituta: " + substitute, ensure_ascii=False)})\n')
        index = text.index(marker)
        if PREFIX not in text[max(0, index - 400):index]:
            text = text[:index] + decorator + text[index:]
            path.write_bytes((text.replace('\n', '\r\n') if crlf else text).encode('utf-8'))
        done.append({'file': name, 'test': test, 'reason': reason, 'substitute': substitute})
    Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/pruebas_archivadas.json').write_text(
        json.dumps(done, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(len(done), 'pruebas archivadas')


if __name__ == '__main__':
    main()
