# Correspondencia de pruebas (revisión 18)

Generado por `herramientas/correspondencia_pruebas.py` comparando el punto de restauración con la copia.

| Estado | Pruebas |
|---|---|
| igual | 1095 |
| migrada | 28 |
| archivada | 37 |
| retirada | 0 |
| nueva | 45 |

| Suite | Prueba | Estado | Motivo o cambio |
|---|---|---|---|
| verificar_aplicabilidad_documental.py | DocumentaryApplicabilityTests.test_applicability_contract_is_required_by_strict_sdk_schema | archivada | contrato de aplicabilidad en el esquema de la operación retirado; sustituta: ReglasCheckFormatTests |
| verificar_aplicabilidad_documental.py | DocumentaryApplicabilityTests.test_historical_and_current_documents_reach_the_review | migrada | # Revisión 18: la documentación (histórica y actual) llega a la comprobación por regla, no a la operación. \| self.assertNotIn('documentation_evidence', payload) \| texts = [fragment['text'] for fragment in SOPORTE_R18._M18['fragments']] \| self.assertIn(SCOPE_RULE['documentation_evidence'][0]['text'], texts) \| self.assertIn('current documents', texts) |
| verificar_aplicabilidad_documental.py | DocumentaryApplicabilityTests.test_missing_duplicate_or_wrong_criterion_checks_are_rejected | archivada | comprobaciones por criterio duplicadas u omitidas: imposibles con el formato cerrado; sustituta: ReglasCheckFormatTests |
| verificar_cobertura_formulas.py | FormulaCoverageTests.test_each_aspect_requires_literal_documents_and_sql | migrada | # Revisión 18: la evidencia es de cada regla; la mutación hace que la regla cite esa evidencia. \| units_of(data)['u2']['evidence_ids'] = [data['documentary_rule_checks'][0]['evidence'][0]['evidence_id']] \| units_of(data)['u2']['evidence_ids'] = [data['documentary_rule_checks'][0]['evidence'][0]['evidence_id']] \| # Revisión 18: la evidencia es de cada regla; la no resoluble deja la regla sin eviden |
| verificar_cobertura_formulas.py | FormulaCoverageTests.test_formula_checks_are_required_in_strict_sdk_contract | archivada | esquema por unidad de fragmento (UnitsFragment) retirado; sustituta: ReglasCheckFormatTests |
| verificar_cobertura_formulas.py | FormulaCoverageTests.test_missing_duplicate_or_partial_aspects_block_approval | archivada | comprobaciones documentales duplicadas u omitidas: imposibles con el formato cerrado por regla; sustituta: ReglasCheckFormatTests |
| verificar_condiciones_documentales.py | ContiguousSqlReferenceTests.test_reviewer_instruction_on_contiguity | migrada | self.assertIn('code debe ser contiguo: si no lo es, da una referencia por fragmento contiguo', CHECK_PROMPT_R18) |
| verificar_condiciones_documentales.py | DocumentReferenceTests.test_reviewer_receives_numbered_fragments_and_no_quote_contract | archivada | la revisión de la operación ya no recibe fragmentos numerados; la comprobación recibe reglas; sustituta: ReglasCheckRequestTests |
| verificar_condiciones_documentales.py | DocumentaryConditionTests.test_condition_statuses_and_evidence | migrada | # Revisión 18: la evidencia es de cada regla. \| 'implementada sin evidencia verificable para sla_rule'), |
| verificar_condiciones_documentales.py | DocumentaryConditionTests.test_corrected_sql_with_complete_explicit_classification_is_accepted | archivada | cobertura de texto por unidades de fragmento y su registro [SQL DOCUMENTARY CONDITIONS] retirados; sustituta: ReglasExtractionValidationTests |
| verificar_condiciones_documentales.py | DocumentaryConditionTests.test_coverage_is_not_extraction_exhaustiveness | archivada | cobertura de texto por unidades de fragmento retirada; la cobertura es de la extracción; sustituta: ReglasExtractionValidationTests |
| verificar_condiciones_documentales.py | DocumentaryConditionTests.test_omitting_a_condition_prevents_coverage | archivada | cobertura de texto por unidades de fragmento retirada; omisiones medidas por E1; sustituta: ReglasExtractionMeaningTests |
| verificar_condiciones_documentales.py | DocumentaryConditionTests.test_recorded_candidate_is_rejected_even_with_valid_citations | archivada | registro [SQL DOCUMENTARY CONDITIONS] del contrato por unidad retirado; sustituta: ReglasDecideTests |
| verificar_condiciones_documentales.py | SingleRepairDefectsTests.test_repair_receives_structural_and_documentary_defects | migrada | ['SQLOperationReview', 'SQLCriteriaReview', \| 'SQLOperationReview']) |
| verificar_contradicciones_operacion.py | OperationIssueContractTests.test_schema_and_prompt | migrada | self.assertIn('null_propagation tiene status=verified', CHECK_PROMPT_R18) \| self.assertIn('eso no acredita los datos inconsistentes', CHECK_PROMPT_R18) |
| verificar_etiquetas_salida.py | FullPathTests.test_valid_query_with_label_is_accepted_and_executed | migrada | # Revisión 18: la evidencia documental llega a la comprobación por regla, no a la operación. \| self.assertNotIn(DOC, payload) \| self.assertIn(DOC, [fragment['text'] for fragment in SOPORTE_R18._M18['fragments']]) |
| verificar_evidencia_revisor_sla.py | RecordedRunTests.test_recorded_sequence_now_fails_only_on_structure | migrada | self.assertEqual([fmt.__name__ for fmt in formats], ['SQLOperationReview'] * 2) |
| verificar_evidencia_revisor_sla.py | RecordedRunTests.test_repair_addressing_every_defect_reaches_an_admitted_sql | migrada | ['SQLOperationReview', vm.SQLCriteriaReview, \| 'SQLOperationReview']) |
| verificar_hechos_operacion.py | GroupingIdentityFactsTests.test_reviewer_rejection_is_not_overridden | migrada | # Revisión 18: la parte documental la recibe la comprobación por regla (M18), no la operación. \| reasons = json.dumps(SOPORTE_R18._M18['operation_reply'], ensure_ascii=False) \| contract = json.loads(developer[developer.index('{"domain_entity_binding"'):]) |
| verificar_hechos_operacion.py | ReviewerContractFactsTests.test_operation_review_payload_and_prompts | migrada | self.assertIn('filter_contexts lo marca positive_filter', CHECK_PROMPT_R18) |
| verificar_piloto_revision16.py | R16CriteriaReferenceTests.test_recorded_criteria_review_now_reaches_the_operation_review | migrada | self.assertEqual(formats, ['SQLCriteriaReview', 'SQLOperationReview']) |
| verificar_piloto_revision16.py | R16CriteriaReferenceTests.test_with_the_correct_range_the_same_review_reaches_the_operation_review | migrada | self.assertEqual(formats, ['SQLCriteriaReview', 'SQLOperationReview']) |
| verificar_piloto_revision16.py | R16EvidenceBeforeVerdictTests.test_recorded_review_is_rejected_by_its_own_incoherence | archivada | incoherencia entre clasificación de unidades y veredicto: contrato por unidad retirado; sustituta: ReglasDecideTests |
| verificar_piloto_revision16.py | R16EvidenceBeforeVerdictTests.test_schema_asks_for_evidence_before_the_verdict | archivada | orden de propiedades del contrato documental de la operación retirado; sustituta: ReglasCheckFormatTests |
| verificar_piloto_revision16.py | R16PilotRecordedRejectionTests.test_null_propagation_fact_now_reaches_the_reviewer_for_the_pilot_sql | migrada | contract = json.loads(developer[developer.index('{"domain_entity_binding"'):]) \| self.assertIn('no exijas un valor residual', CHECK_PROMPT_R18) \| self.assertNotIn('units: decide CADA unidad numerada de CADA fragmento', developer)  # retirado (revisión 18) |
| verificar_piloto_revision16.py | R16PilotRecordedRejectionTests.test_recorded_false_not_implemented_of_ejecucion_4_is_preserved | migrada | self.assertEqual(formats, ['SQLCriteriaReview', 'SQLOperationReview']) |
| verificar_piloto_revision16.py | R16PilotRecordedRejectionTests.test_the_correct_sql_is_still_rejected_and_every_review_defect_is_named | migrada | self.assertEqual(formats, ['SQLCriteriaReview', 'SQLOperationReview']) \| # Revisión 18: registro de la comprobación por regla; las negaciones sin código y las omitidas son \| # defectos de la revisión (no concluyente) y ninguno se atribuye al SQL. \| if item.startswith('[SQL DOCUMENTARY RULE CHECK]')] \| self.assertGreater(logged['rules'], 0) \| self.assertGreater(logged['review_errors'], 0) \| self.as |
| verificar_piloto_revision16.py | R16UnitChecklistContractTests.test_old_contract_fields_are_not_in_the_review_schema | archivada | la revisión de la operación ya no tiene parte documental; sustituta: ReglasOperationContractTests |
| verificar_piloto_revision16.py | R16UnitChecklistContractTests.test_schema_requires_a_decision_for_every_unit_of_every_fragment | archivada | lista de decisiones por unidad retirada; una decisión por regla; sustituta: ReglasCheckFormatTests |
| verificar_piloto_revision16.py | R16UnitChecklistRuleTests.test_each_defect_blocks_on_its_side | archivada | _documentary_rule_errors retirado; sustituta: ReglasDecideTests |
| verificar_piloto_revision16.py | R16UnitChecklistRuleTests.test_invalid_evidence_blocks_even_when_units_cite_it | archivada | evidencia compartida por id retirada; cada regla cita su código; sustituta: ReglasDecideTests |
| verificar_piloto_revision16.py | R16UnitChecklistRuleTests.test_prior_applicability_does_not_prove_the_sql | archivada | _documentary_rule_errors retirado; sustituta: ReglasPriorApplicabilityTests |
| verificar_piloto_revision16.py | R16UnitChecklistRuleTests.test_where_the_sla_rule_is_now_verified | archivada | una comprobación por criterio en la operación retirada; comprobación por regla obligatoria; sustituta: ReglasValidatorIntegrationTests |
| verificar_piloto_revision16.py | R17PilotExecution5Tests.test_the_false_rejection_is_reproduced_and_blocks | migrada | # Revisión 18: sin copias solapadas que decidir (la estructura de página no las tiene). \| self.assertNotIn('Decisión documental incoherente en el solape', review_side) |
| verificar_piloto_revision16.py | R17RowFilterInventoryTests.test_inventory_reaches_the_reviewer_contract | migrada | contract = json.loads(developer[developer.index('{"domain_entity_binding"'):]) \| self.assertIn('verified_facts.row_filters reconstruye del texto', CHECK_PROMPT_R18) \| self.assertIn('Es estructura, no prueba de que una condición implemente la regla', CHECK_PROMPT_R18) |
| verificar_piloto_revision16.py | R17SelectionApplicabilityTests.test_ineligible_or_inactive_keys_do_not_accredit_the_selection | archivada | _documentary_rule_errors retirado; sustituta: ReglasPriorApplicabilityTests |
| verificar_piloto_revision16.py | R17SelectionApplicabilityTests.test_production_path_blocks_a_prior_with_an_inactive_key | archivada | construía la revisión con DocumentaryEvidence (retirado); sustituta: ReglasPriorApplicabilityTests |
| verificar_piloto_revision16.py | R17SelectionApplicabilityTests.test_valid_selection_key_is_accepted | archivada | _documentary_rule_errors retirado; sustituta: ReglasPriorApplicabilityTests |
| verificar_reconstruccion_0d0961024c71.py | R15ChainTests.test_correct_repair_is_accepted_and_executed_once | migrada | # Revisión 18: una comprobación por regla de las páginas de los fragmentos recibidos, sin defectos. \| checks = [json.loads(item) for item in lines_of(log, 'SQL DOCUMENTARY RULE CHECK')] \| self.assertEqual(set(checks[-1]['pages']), {str(f['page_id']) for f in LOG_FRAGMENTS}) \| self.assertEqual((checks[-1]['sql_errors'], checks[-1]['review_errors']), (0, 0)) |
| verificar_reconstruccion_0d0961024c71.py | R15ChainTests.test_incorrect_repairs_are_blocked_by_their_unmet_condition | migrada | # Revisión 18 (M18): cada unidad de la fila es una regla; se exige la del valor del objetivo. \| 'umbral_mayor_igual': 'Condición documental no implementada para sla_rule: «8 horas»', |
| verificar_reconstruccion_0d0961024c71.py | R15FactsTests.test_facts_reach_the_reviewer | migrada | contract = json.loads(developer[developer.index('{"domain_entity_binding"'):]) \| 'verified_facts.temporal_context', \| self.assertIn(text, CHECK_PROMPT_R18) |
| verificar_reconstruccion_0d0961024c71.py | R15PositionalCoverageTests.test_no_overlap_across_pages_or_below_the_minimum | archivada | cobertura posicional entre fragmentos (uncovered_units) retirada; la estructura de página no tiene copias; sustituta: ReglasStructureTests |
| verificar_reconstruccion_0d0961024c71.py | R15PositionalCoverageTests.test_overlap_is_positional_and_directional | archivada | cobertura posicional entre fragmentos retirada; sustituta: ReglasStructureTests |
| verificar_reconstruccion_0d0961024c71.py | R15PositionalCoverageTests.test_repeated_table_labels_are_not_covered_by_equal_text | archivada | cobertura posicional entre fragmentos retirada; filas de tabla con su contexto; sustituta: ReglasStructureTests |
| verificar_reconstruccion_0d0961024c71.py | R15RecordedRunTests.test_first_review_defects_are_reported_as_review_defects | migrada | # Revisión 18: las 18 unidades omitidas son reglas indeterminadas (defectos de la revisión). \| first = json.loads(lines_of(run['log'], 'SQL DOCUMENTARY RULE CHECK')[0]) \| self.assertGreaterEqual(first['review_errors'], 18) |
| verificar_reconstruccion_0d0961024c71.py | R15RecordedRunTests.test_recorded_run_is_still_rejected_with_the_same_calls | migrada | self.assertEqual(run['formats'], ['SQLOperationReview'] * 2) |
| verificar_reconstruccion_0d0961024c71.py | R15RecordedRunTests.test_second_review_contradictions_are_detected_and_logged | migrada | logged = [json.loads(item) for item in lines_of(run['log'], 'SQL DOCUMENTARY RULE CHECK')] \| self.assertGreater(logged[1]['sql_errors'], 0)  # revisión 18 |
| verificar_reconstruccion_0d0961024c71.py | R15RejectionGroupingTests.test_invalid_applicability_still_checks_and_logs_conditions | archivada | registro [SQL DOCUMENTARY CONDITIONS] retirado; sustituta: ReglasValidatorIntegrationTests |
| verificar_reglas_automaticas.py | ReglasAutonomyTests.test_llm_config_defaults_and_validation | nueva |  |
| verificar_reglas_automaticas.py | ReglasAutonomyTests.test_new_services_contain_no_domain_literals | nueva |  |
| verificar_reglas_automaticas.py | ReglasCheckFormatTests.test_closed_format_one_decision_per_rule_and_assertion | nueva |  |
| verificar_reglas_automaticas.py | ReglasCheckFormatTests.test_one_shared_decision_definition_with_the_same_contract | nueva |  |
| verificar_reglas_automaticas.py | ReglasCheckRequestTests.test_check_call_uses_the_configured_model | nueva |  |
| verificar_reglas_automaticas.py | ReglasCheckRequestTests.test_payload_rules_context_relations_and_prompt | nueva |  |
| verificar_reglas_automaticas.py | ReglasControlledFailureTests.test_orchestrator_classifies_each_documentary_failure | nueva |  |
| verificar_reglas_automaticas.py | ReglasControlledFailureTests.test_sql_service_does_not_repair_documentary_unavailability | nueva |  |
| verificar_reglas_automaticas.py | ReglasDecideTests.test_all_implemented_with_resolvable_code_is_accepted | nueva |  |
| verificar_reglas_automaticas.py | ReglasDecideTests.test_each_status_on_its_side | nueva |  |
| verificar_reglas_automaticas.py | ReglasDecideTests.test_nothing_implemented_is_inconclusive_and_ambiguity_is_an_exception | nueva |  |
| verificar_reglas_automaticas.py | ReglasExhaustivenessTests.test_an_added_temporal_exclusion_violates_exhaustiveness | nueva |  |
| verificar_reglas_automaticas.py | ReglasExhaustivenessTests.test_each_explanation_of_a_cited_exclusion_is_named | nueva |  |
| verificar_reglas_automaticas.py | ReglasExhaustivenessTests.test_found_without_evidence_or_undetermined_is_inconclusive | nueva |  |
| verificar_reglas_automaticas.py | ReglasExhaustivenessTests.test_omitting_a_listed_case_is_the_case_not_exhaustiveness | nueva |  |
| verificar_reglas_automaticas.py | ReglasExhaustivenessTests.test_user_filters_and_other_applicable_rules_are_not_extra_exclusions | nueva |  |
| verificar_reglas_automaticas.py | ReglasExtractionFlowTests.test_cache_key_changes_with_version_content_contract_and_model | nueva |  |
| verificar_reglas_automaticas.py | ReglasExtractionFlowTests.test_one_correction_then_cached_without_new_calls | nueva |  |
| verificar_reglas_automaticas.py | ReglasExtractionFlowTests.test_persistent_invalid_or_empty_extraction_fails_without_acceptance | nueva |  |
| verificar_reglas_automaticas.py | ReglasExtractionMeaningTests.test_exception_of_the_wrong_rule | nueva |  |
| verificar_reglas_automaticas.py | ReglasExtractionMeaningTests.test_exhaustiveness_about_the_wrong_list_or_as_an_obligation | nueva |  |
| verificar_reglas_automaticas.py | ReglasExtractionMeaningTests.test_lost_applicability_condition | nueva |  |
| verificar_reglas_automaticas.py | ReglasExtractionMeaningTests.test_omission_of_a_condition | nueva |  |
| verificar_reglas_automaticas.py | ReglasExtractionMeaningTests.test_reference_extraction_passes | nueva |  |
| verificar_reglas_automaticas.py | ReglasExtractionValidationTests.test_reference_extraction_is_valid_and_assembled_by_the_backend | nueva |  |
| verificar_reglas_automaticas.py | ReglasExtractionValidationTests.test_relations_across_sections_are_accepted | nueva |  |
| verificar_reglas_automaticas.py | ReglasExtractionValidationTests.test_structural_defects_are_rejected | nueva |  |
| verificar_reglas_automaticas.py | ReglasExtractionValidationTests.test_unresolved_references_are_reported_as_limitations | nueva |  |
| verificar_reglas_automaticas.py | ReglasInstallerTests.test_installer_reports_incompatible_tables_and_backfill_defaults_to_simulation | nueva |  |
| verificar_reglas_automaticas.py | ReglasM18MigrationTests.test_conflicting_overlap_copies_keep_the_most_restrictive_decision | nueva |  |
| verificar_reglas_automaticas.py | ReglasOperationContractTests.test_operation_contract_without_documentary_part | nueva |  |
| verificar_reglas_automaticas.py | ReglasPersistenceTests.test_document_build_carries_the_structure_of_the_same_storage | nueva |  |
| verificar_reglas_automaticas.py | ReglasPersistenceTests.test_save_replaces_other_versions_and_their_rules_without_commit | nueva |  |
| verificar_reglas_automaticas.py | ReglasPersistenceTests.test_sync_saves_the_structure_in_the_chunk_transaction_and_delete_removes_it | nueva |  |
| verificar_reglas_automaticas.py | ReglasPriorApplicabilityTests.test_row_dependent_columns_must_be_code_of_the_sql | nueva |  |
| verificar_reglas_automaticas.py | ReglasPriorApplicabilityTests.test_selection_keys_universal_and_unknown_modes | nueva |  |
| verificar_reglas_automaticas.py | ReglasStructureLookupTests.test_missing_mismatched_or_unidentified_structure | nueva |  |
| verificar_reglas_automaticas.py | ReglasStructureLookupTests.test_stored_structure_of_the_fragment_version | nueva |  |
| verificar_reglas_automaticas.py | ReglasStructureTests.test_generic_html_forms_nested_ordered_lists_and_stable_ids | nueva |  |
| verificar_reglas_automaticas.py | ReglasStructureTests.test_labels_scope_until_the_next_label_and_context_of_a_unit_group | nueva |  |
| verificar_reglas_automaticas.py | ReglasStructureTests.test_original_list_structure_is_recovered_from_html | nueva |  |
| verificar_reglas_automaticas.py | ReglasStructureTests.test_table_rows_keep_their_columns_and_bold_paragraphs_are_titles | nueva |  |
| verificar_reglas_automaticas.py | ReglasValidatorIntegrationTests.test_an_unmet_rule_rejects_and_the_operation_review_has_no_documentary_part | nueva |  |
| verificar_reglas_automaticas.py | ReglasValidatorIntegrationTests.test_missing_structure_is_a_controlled_documentary_failure_before_any_review | nueva |  |
| verificar_reglas_automaticas.py | ReglasValidatorIntegrationTests.test_rules_are_extracted_once_per_page_then_cached_and_checked | nueva |  |
| verificar_reparacion_reglas_condicionales.py | ConditionalRepairTests.test_documentary_review_contract_only_accepts_documentary_keys_and_qualified_columns | archivada | contrato documental de la operación retirado; sustituta: ReglasOperationContractTests |
| verificar_retiro_ausente_y_prueba_documental.py | DocumentaryProofTests.test_claimed_governing_column_absent_in_sql_is_rejected | archivada | columna de aplicabilidad declarada por la operación (sin revisión de predicados) retirada; sustituta: ReglasPriorApplicabilityTests |
| verificar_retiro_ausente_y_prueba_documental.py | DocumentaryProofTests.test_column_name_in_literal_is_not_a_column_reference | archivada | columna de aplicabilidad declarada por la operación retirada; sustituta: ReglasPriorApplicabilityTests |
| verificar_retiro_ausente_y_prueba_documental.py | DocumentaryProofTests.test_invented_sql_fragment_cannot_prove_dependency | migrada | # Revisión 18 (M17 + M18): el aspecto verificado con SQL no verificable deja las reglas indeterminadas. \| with self.assertRaisesRegex(ValueError,'evidencia SQL no verificable'): |
| verificar_retiro_ausente_y_prueba_documental.py | DocumentaryProofTests.test_selection_proof_cannot_use_removed_criterion | archivada | selección declarada por la operación retirada; sustituta: ReglasPriorApplicabilityTests |
| verificar_revision_documental_coherente.py | CoherentDocumentaryReviewTests.test_complete_generation_to_final_review_executes_once_with_prior_context | migrada | if fmt.__name__ == 'SQLOperationReview':  # revisión 18: formato de la operación \| # Revisión 18: la revisión de predicados ya no va a la operación; su aplicabilidad la comprueba el backend. \| self.assertNotIn('prior_predicate_reviews',developer) |
| verificar_revision_documental_coherente.py | CoherentDocumentaryReviewTests.test_row_mode_cannot_contain_population_or_self_keys | archivada | modo declarado por la revisión de la operación (sin revisión de predicados) retirado; sustituta: ReglasPriorApplicabilityTests |
| verificar_revision_documental_coherente.py | CoherentDocumentaryReviewTests.test_selection_mode_unavailable_without_independent_filter | archivada | modo declarado por la revisión de la operación retirado; sustituta: ReglasPriorApplicabilityTests |
| verificar_revision_documental_coherente.py | CoherentDocumentaryReviewTests.test_strict_sdk_schema_supports_mode_variants | archivada | variantes de modo en el esquema de la operación retiradas; sustituta: ReglasCheckFormatTests |
| verificar_revision_documental_coherente.py | CoherentDocumentaryReviewTests.test_universal_cannot_contain_attribute_dependencies | archivada | modo declarado por la revisión de la operación retirado; sustituta: ReglasPriorApplicabilityTests |
| verificar_revision_predicados_sla.py | RecordedCandidateTests.test_operation_review_variants_keep_the_column_description | archivada | variantes de la operación con applicability_columns retiradas; sustituta: ReglasOperationContractTests |
| verificar_sin_criterios_documentales.py | EmptyDocumentaryContractTests.test_current_documentary_criteria_still_require_their_checks | archivada | una comprobación por criterio retirada; la comprobación por regla es obligatoria; sustituta: ReglasValidatorIntegrationTests |
| verificar_sin_criterios_documentales.py | EmptyDocumentaryContractTests.test_empty_list_is_required_by_strict_sdk_schema | archivada | campo documentary_rule_checks retirado de la operación; sustituta: ReglasOperationContractTests |
| verificar_sin_criterios_documentales.py | EmptyDocumentaryContractTests.test_forged_check_still_rejected_if_provider_contract_is_bypassed | archivada | DocumentaryRuleCheck retirado; sustituta: ReglasOperationContractTests |
| verificar_sin_criterios_documentales.py | EmptyDocumentaryContractTests.test_format_is_per_request_and_does_not_mutate_global_model | archivada | formato documental por petición de la operación retirado; sustituta: ReglasOperationContractTests |
| verificar_sin_criterios_documentales.py | EmptyDocumentaryContractTests.test_recorded_population_check_cannot_be_emitted_by_contract | migrada | # Revisión 18: la operación ya no tiene parte documental: no puede emitirla. \| self.assertNotIn('documentary_rule_checks', fmt.model_validate(data).model_dump()) |
| verificar_sin_criterios_documentales.py | EmptyDocumentaryContractTests.test_stale_evidence_and_prior_reviews_do_not_become_active | migrada | self.assertNotIn('documentation_evidence', user)  # revisión 18: la operación no la recibe \| self.assertNotIn('documentary_criterion_keys',developer)  # revisión 18: la operación no tiene parte documental \| self.assertNotIn('prior_predicate_reviews',developer) |
