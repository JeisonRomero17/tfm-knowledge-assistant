"""Controles negativos de la revisión 18 (sin red ni LLM), con el arnés de la revisión 17.

Cada mutante desactiva UN control en una copia (nunca en el árbol de trabajo) y ejecuta todas las suites una
vez; antes se ejecuta la copia sin mutar. Cada mutante declara la clase de prueba que debe detectarlo.

Uso, desde la copia aislada (destino corto):
    ..\\.venv\\Scripts\\python.exe -X utf8 docs\\revisiones\\ETIQUETAS_SALIDA\\revision_18\\herramientas\\mutantes18.py . %TEMP%\\m18 [nombre ...]
"""
import importlib.util
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    'mutantes17', Path(__file__).resolve().parents[2] / 'revision_17' / 'herramientas' / 'mutantes17.py')
M17 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M17)

ST = 'backend/app/services/confluence_structure_service.py'
RS = 'backend/app/services/documentary_rule_service.py'
CS = 'backend/app/services/documentary_rule_check_service.py'
SV = 'backend/app/services/sql_semantic_validator_service.py'
TS = 'backend/app/services/text_to_sql_service.py'
AS = 'backend/app/services/analysis_state_service.py'
SS = 'backend/app/services/structured_sql_service.py'
EV = 'docs/revisiones/ETIQUETAS_SALIDA/revision_18/evaluacion/evaluar_extraccion.py'
MUTANTS = {
    'listas_aplanadas': (ST, "            elif name in LISTS:\n", "            elif False:\n", 'ReglasStructureTests'),
    'etiqueta_sin_alcance': (ST, "            self.label = (block_id, bold)\n", "            pass\n", 'ReglasStructureTests'),
    'sin_frase_introductoria': (ST, "        intro = self.previous if parent is None and self.previous and "
                                    "self.previous['text'].endswith(':') else None\n",
                                "        intro = None\n", 'ReglasStructureTests'),
    'sin_cobertura_de_unidades': (RS, "    if missing:\n", "    if False:\n", 'ReglasExtractionValidationTests'),
    'sin_contiguidad': (RS, "        if numbers and numbers != list(range(numbers[0], numbers[0] + len(numbers))):\n",
                        "        if False:\n", 'ReglasExtractionValidationTests'),
    'excepcion_de_cualquier_regla': (RS, '                elif rules[target].kind not in ("obligation", "prohibition"):\n',
                                     '                elif False:\n', 'ReglasExtractionValidationTests'),
    'about_sin_validar': (RS, '                elif target not in rules and not (target in blocks and blocks[target]["kind"] '
                              'in ("list", "table")):\n', '                elif False:\n', 'ReglasExtractionValidationTests'),
    'applies_when_no_literal': (RS, "                if not (find_literal(quote, text, DOCUMENT) or "
                                    "find_literal(quote, context, DOCUMENT)):\n",
                                "                if False:\n", 'ReglasExtractionValidationTests'),
    'sin_cache': (RS, "    if cached is not None:\n        return cached\n", "", 'ReglasExtractionFlowTests'),
    'version_distinta_aceptada': (RS, "        match = [structure for stored_version, _, structure in stored if stored_version == version]\n",
                                  "        match = [structure for _, _, structure in stored]\n", 'ReglasStructureLookupTests'),
    'negacion_sin_codigo_es_defecto_sql': (CS, "            if not error and reason:\n", "            if True:\n",
                                           'ReglasDecideTests'),
    'implementada_sin_evidencia_aceptada': (CS, "        elif status == \"implemented\":\n            if error:\n",
                                            "        elif status == \"implemented\":\n            if False:\n",
                                            'ReglasDecideTests'),
    'filtro_del_usuario_como_exclusion': (CS, "            if _explained(fragments, list(user_fragments)):\n",
                                          "            if False:\n", 'ReglasExhaustivenessTests'),
    'caso_del_conjunto_como_exclusion': (CS, "            elif _explained(fragments, member_code):\n",
                                         "            elif False:\n", 'ReglasExhaustivenessTests'),
    'ambiguedad_ignorada': (CS, '        if rule.get("ambiguous") and status not in (None, "not_applicable"):\n',
                            '        if False:\n', 'ReglasDecideTests'),
    'reparacion_de_documentacion_no_disponible': (
        'backend/app/services/sql_service.py', "            if isinstance(exc, DocumentaryUnavailable):\n                raise\n",
        "", 'ReglasControlledFailureTests'),
    'fallo_documental_sin_clasificar': (
        'backend/app/services/orchestrator_service.py', "        if isinstance(error, DocumentaryUnavailable):\n",
        "        if False:\n", 'ReglasControlledFailureTests'),
    'aplicabilidad_previa_sin_contraste': (SV, "            if key in priors:\n", "            if False:\n", None),
    'estructura_sin_guardar': ('backend/app/services/confluence_sync_service.py',
                               "                save_page_structure(\n                    connection,\n"
                               "                    document[\"page_structure\"],\n                )\n", "",
                               'ReglasPersistenceTests'),
    'M18_menos_restrictivo': ('soporte_citas_sql.py', "        worst = min(decisions, key=lambda d: _M18_RANK.get(d.get('status'), 1))\n",
                              "        worst = max(decisions, key=lambda d: _M18_RANK.get(d.get('status'), 1))\n", None),
    'evaluador_sin_omisiones': (EV, "        elif all(rule['kind'] == 'informative' for rule in holders):\n",
                                "        elif False:\n", 'ReglasExtractionMeaningTests'),
    # Corrección A/B y criterio de excepción tras E1 (reevaluación 1).
    'A_sin_agrupacion': (EV, "    for expected in reference.get('grouped_with', []):\n", "    for expected in []:\n",
                         'ReglasEvaluadorCorregidoTests'),
    'A_aislada_sin_relacion_aceptada': (EV, "                if not (rule['kind'] == 'exception' and _reaches(rule, by_id, [anchor])):\n",
                                        "                if False:\n", 'ReglasEvaluadorCorregidoTests'),
    'A_agrupacion_entre_bloques': (EV, "            elif not all(_siblings(own[0], unit) for unit in rule['units']):\n",
                                   "            elif False:\n", 'ReglasEvaluadorCorregidoTests'),
    'B_solo_applies_when': (EV, "            ok = ok or in_text or in_context or in_quotes\n", "            ok = ok or in_quotes\n",
                            'ReglasEvaluadorCorregidoTests'),
    'B_texto_de_otro_bloque': (EV, "                          if any(_block(unit) == _block(mine) for mine in own))\n",
                               "                          )\n", 'ReglasEvaluadorCorregidoTests'),
    'B_contexto_ignorado': (EV, "            in_context = any(condition in item['text'] for item in rule.get('context', []))\n",
                            "            in_context = False\n", 'ReglasEvaluadorCorregidoTests'),
    'excepcion_no_prevista_aceptada': (EV, "        if rule['kind'] == 'exception' and not any(fragment in rule['text'] for fragment in listed):\n",
                                       "        if False:\n", 'ReglasEvaluadorCorregidoTests'),
    'destino_de_excepcion_sin_validar': (EV, "                if not _reaches(rule, by_id, allowed):\n", "                if False:\n",
                                         'ReglasEvaluadorCorregidoTests'),
    'avisos_como_errores': (EV, "    report['passes'] = not any(report[key] for key in report)\n",
                            "    report['passes'] = not any(report[key] for key in report) and not warnings\n",
                            'ReglasEvaluadorCorregidoTests'),
    'ambiguedad_no_comprobada': (EV, "        if any(rule['ambiguous'] for rule in _rules_with(rules, text)):\n", "        if False:\n",
                                 'ReglasEvaluadorCorregidoTests'),
    # Corrección de _explained tras E2 (ejecución 1): una cita amplia que contiene la exclusión no la explica.
    'cita_amplia_explica': (CS, "        covered = _covered(tokens, explaining_fragments)\n",
                            "        if any(_contains(_tokens(o), tokens) for o in explaining_fragments):\n            continue\n"
                            "        covered = _covered(tokens, explaining_fragments)\n", 'ReglasExclusionCitadaTests'),
    'sin_recorte_de_conectores': (CS, "    return tokens[start:end]\n", "    return tokens\n", 'ReglasExhaustivenessTests'),
    # Hechos: timezone('<zona>', x) y decisión de una exclusión de más acreditada (tras E2, ejecución 1).
    'timezone_no_reconocida': ('backend/app/services/sql_operation_facts_service.py', "    return 'timezone()'\n", "    return None\n", 'ReglasZonaTimezoneTests'),
    'timezone_de_otro_esquema': ('backend/app/services/sql_operation_facts_service.py', "    if cursor >= 2 and tokens[cursor - 2] == '.' and not (cursor >= 3 and words[cursor - 3] == 'pg_catalog'):\n",
                                 "    if False:\n", 'ReglasZonaTimezoneTests'),
    'timezone_de_un_argumento': ('backend/app/services/sql_operation_facts_service.py', "            return None  # más de dos argumentos\n", "            pass\n", 'ReglasZonaTimezoneTests'),
    'timezone_no_estricta': ('backend/app/services/sql_operation_facts_service.py', "            index += 4  # timezone('<zona>', x): función STRICT de pg_catalog, NULL si x es NULL; queda «x )»\n",
                             "            return None\n", 'ReglasZonaTimezoneTests'),
    'timezone_zona_no_literal': ('backend/app/services/sql_operation_facts_service.py', "and expression[index + 1] == '(' and expression[index + 2].startswith(\"'\") and expression[index + 3] == ','):\n",
                                 "and expression[index + 1] == '(' and expression[index + 3] == ','):\n", 'ReglasZonaTimezoneTests'),
    'exclusion_sin_acreditar_es_defecto': (CS, "                if not corroborated and _within(fragments, citations):\n", "                if False:\n",
                                           'ReglasExclusionCitadaTests'),
    'cualquier_negacion_acredita': (CS, "                corroborated = _corroborated(fragments, citations, negated_fragments)\n",
                                    "                corroborated = bool(negated_fragments)\n", 'ReglasExclusionCitadaTests'),
    'negacion_amplia_acredita': (CS, "        explained, negated = _covered(tokens, explaining_fragments), _covered(tokens, negated_fragments)\n",
                                 "        explained = _covered(tokens, explaining_fragments)\n"
                                 "        negated = [any(_contains(_trim(_tokens(n)), _trim(tokens)) for n in negated_fragments)] * len(tokens)\n",
                                 'ReglasExclusionCitadaTests'),
    'exclusion_sin_motivo_es_defecto': (CS, "                if not corroborated and not reason:\n", "                if False:\n",
                                        'ReglasExclusionCitadaTests'),
    'negaciones_sin_registrar': (CS, "                negated_fragments += fragments\n", "                pass\n", 'ReglasExclusionCitadaTests'),
    # Modelo configurable de generación/reparación y conversión del instante actual (preparación de la 2.ª E3).
    'generacion_con_modelo_fijo': ('backend/app/services/text_to_sql_service.py', '                **request_options("sql_generation"),\n\n                input=build_sql_messages(payload),\n',
                                   '                model=self.model,\n\n                input=build_sql_messages(payload),\n', 'ReglasModeloGeneracionTests'),
    'reparacion_con_modelo_fijo': ('backend/app/services/text_to_sql_service.py', '                **request_options("sql_generation"),\n                input=build_sql_messages(payload),\n                text_format=repair_format,\n',
                                   '                model=self.model,\n                input=build_sql_messages(payload),\n                text_format=repair_format,\n',
                                   'ReglasModeloGeneracionTests'),
    'instante_sin_conversion': ('backend/app/services/sql_operation_facts_service.py', "        form = _zone_form(tokens, words, index, end) if end is not None else None\n", "        form = None\n",
                                'ReglasInstanteConvertidoTests'),
    'tipo_resultante_sin_cambio': ('backend/app/services/sql_operation_facts_service.py', "    return _CONVERTED.get(kind, 'unknown')\n", "    return kind\n", 'ReglasInstanteConvertidoTests'),
    'zona_sin_texto': ('backend/app/services/sql_operation_facts_service.py', "        return tokens[index + 4] if index + 4 < len(tokens) else None\n", "        return None\n",
                       'ReglasInstanteConvertidoTests'),
    'prompt_exige_conversion_por_columna': (CS, '    "su zona y el tipo resultante (result_type). La zona puede fijarse convirtiendo las columnas o el instante "\n',
                                            '    "su zona y el tipo resultante (result_type). La zona puede fijarse convirtiendo las columnas "\n',
                                            'ReglasInstanteConvertidoTests'),
    'criterio_retirado_del_contrato': (RS, '    "al bloque o a las reglas del conjunto. Excepción frente a obligación condicional: compara la regla con "\n',
                                       '    "al bloque o a las reglas del conjunto. Compara la regla con "\n', 'ReglasEvaluadorCorregidoTests'),
    # Opción 1 tras E3b: capacidades del modo estructurado contrastadas con el plan de salida.
    'sin_comprobacion_de_capacidad': (TS, '        dimensions or output_plan.unsupported_features or output_plan.operation == "other"\n',
                                      '        output_plan.unsupported_features or output_plan.operation == "other"\n',
                                      'ReglasCapacidadEstructuradaTests'),
    'metrica_como_dimension': (TS, '            if field.resolved and field.columns and field.derivation != "aggregate"\n',
                               '            if field.resolved and field.columns\n', 'ReglasCapacidadEstructuradaTests'),
    'constante_como_dimension': (TS, '            if field.resolved and field.columns and field.derivation != "aggregate"\n',
                                 '            if field.resolved and field.derivation != "aggregate"\n',
                                 'ReglasCapacidadEstructuradaTests'),
    'filtro_como_dimension': (TS, '            and not only_filter(field)]\n', '            ]\n', 'ReglasCapacidadEstructuradaTests'),
    # Opción 3 (citas amplias): estos dos se reapuntan al código nuevo; la población ya no es tramo de filtro.
    'poblacion_cubre_caracteres': (TS, '        return bool(covered) and all(any(start <= index < end for start, end in filters) for index in covered)\n',
                                   '        return bool(covered) and all(any(start <= index < end for start, end in filters + ([population] if population else [])) for index in covered)\n',
                                   'ReglasCitasAmpliasTests'),
    'cobertura_parcial_aceptada': (TS, '        return bool(covered) and all(any(start <= index < end for start, end in filters) for index in covered)\n',
                                   '        return bool(covered) and any(any(start <= index < end for start, end in filters) for index in covered)\n',
                                   'ReglasCapacidadEstructuradaTests'),
    'tramo_de_toda_la_pregunta_aceptado': (TS, '            if key == "population" or position is None or whole(position):\n',
                                           '            if key == "population" or position is None:\n', 'ReglasCitasAmpliasTests'),
    'filtro_compartido_con_poblacion_aceptado': (TS, '                continue  # igual a la población o la contiene: compartida, no discrimina\n',
                                                 '                pass\n', 'ReglasCitasAmpliasTests'),
    'poblacion_sin_tramo_aceptada': (TS, '    if population is not None or "population" not in criteria:\n', '    if True:\n',
                                     'ReglasCitasAmpliasTests'),
    'campo_de_toda_la_pregunta_aceptado': (TS, '        if own is None or whole(own):\n', '        if own is None:\n',
                                           'ReglasCitasAmpliasTests'),
    # Opción 1 (síntesis): columnas reales en la corrección, validación sin cambios.
    'correccion_sin_columnas': ('backend/app/services/synthesis_service.py', '                       if sql_fields else {}),\n',
                                '                       if False else {}),\n', 'ReglasCorreccionColumnasSinteticasTests'),
    'columnas_sin_filtrar_por_error': ('backend/app/services/synthesis_service.py',
                                       '            if not error or "inexistente" not in error:\n', '            if False:\n',
                                       'ReglasCorreccionColumnasSinteticasTests'),
    'operandos_sin_revisar': ('backend/app/services/synthesis_service.py',
                              '            elif claim.derivation is not None:\n', '            elif False:\n',
                              'ReglasCorreccionColumnasSinteticasTests'),
    'agregacion_solo_por_operacion': (TS, '    aggregated = (output_plan.operation == "count" or output_plan.count_target != "none"\n'
                                          '                  or any(field.derivation == "aggregate" for field in output_plan.fields))\n',
                                      '    aggregated = output_plan.operation == "count"\n', 'ReglasCapacidadEstructuradaTests'),
    'cita_repetida_aceptada': (TS, '    return (starts[0], starts[0] + len(span)) if len(starts) == 1 else None\n',
                               '    return (starts[0], starts[0] + len(span)) if starts else None\n',
                               'ReglasCapacidadEstructuradaTests'),
    # La reparación conserva la vía exigida por las capacidades.
    'reparacion_sin_modo_exigido': (TS, '        if payload.get("analysis_scope") and not requires_full_sql and generation_mode == "sql":\n',
                                    '        if False:\n', 'ReglasReparacionCapacidadTests'),
    'modo_sin_registrar': (TS, '            object.__setattr__(result, "_generation_mode", payload.get("generation_mode"))\n',
                           '            object.__setattr__(result, "_generation_mode", None)\n', 'ReglasReparacionCapacidadTests'),
    'modo_sin_transmitir': ('backend/app/services/sql_service.py',
                            '                generation_mode=getattr(generation, "_generation_mode", None),\n', '',
                            'ReglasReparacionCapacidadTests'),
    'reparacion_estructurada_ejecutada': ('backend/app/services/sql_service.py',
                                          '            if (getattr(generation, "_generation_mode", None) == "sql"\n',
                                          '            if (False\n', 'ReglasReparacionCapacidadTests'),
    # C5b de E4: objeción no concluyente en same_selection verificado.
    'objecion_presentacion_no_resuelta': (AS, '        if resolved:\n', '        if False:\n', 'ReglasSeguimientoMismaSeleccionTests'),
    'cualquier_tipo_resuelto': (AS, '        if (len(bound) == 1 and bound[0].claim == "presentation_not_membership"\n',
                                '        if (len(bound) == 1 and True\n', 'ReglasSeguimientoMismaSeleccionTests'),
    'objeciones_duplicadas_aceptadas': (AS, '        if (len(bound) == 1 and bound[0].claim == "presentation_not_membership"\n',
                                        '        if (len(bound) >= 1 and bound[0].claim == "presentation_not_membership"\n',
                                        'ReglasSeguimientoMismaSeleccionTests'),
    'population_resoluble': (AS, '                and bound[0].key != "population"\n', '', 'ReglasSeguimientoMismaSeleccionTests'),
    'clave_no_heredada_resoluble': (AS, '                and bound[0].key in (inherited_criteria or {}).get(bound[0].scope_id, ())):\n',
                                    '                ):\n', 'ReglasSeguimientoMismaSeleccionTests'),
    'valid_false_sin_errores_aceptado': (AS, '    if (not review.valid and not only_inconclusive) or errors:\n', '    if errors:\n',
                                         'ReglasSeguimientoMismaSeleccionTests'),
    'contrato_tipificado_en_todas_las_vias': (AS, '                            and (selection_policy or {}).get("intent") == "same_selection")\n',
                                              '                            or True)\n', 'ReglasSeguimientoMismaSeleccionTests'),
    # C5a: la reparación solo retira campos acreditados (revisión + cita de selección o límite).
    'retirada_sin_issue': (SS, "        named = any(isinstance(issue, dict) and issue.get('aspect') == 'output_fields'\n",
                           "        named = True or any(isinstance(issue, dict) and issue.get('aspect') == 'output_fields'\n",
                           'ReglasReparacionCampoNoPedidoTests'),
    'cualquier_aspecto_acredita': (SS, "        named = any(isinstance(issue, dict) and issue.get('aspect') == 'output_fields'\n",
                                   "        named = any(isinstance(issue, dict) and True\n", 'ReglasReparacionCampoNoPedidoTests'),
    'cita_parcial_acredita': (SS, '        if covered and all(any(start <= index < end for start, end in spans) for index in covered):\n',
                              '        if covered and any(any(start <= index < end for start, end in spans) for index in covered):\n',
                              'ReglasReparacionCampoNoPedidoTests'),
    'solape_con_otro_campo_aceptado': (SS, '        if own is None or any(span and other is not field and span[0] < own[1] and own[0] < span[1]\n',
                                       '        if own is None or any(False\n', 'ReglasReparacionCampoNoPedidoTests'),
    'limite_no_acreditado': (SS, '        if len(found) == 1:\n', '        if False:\n', 'ReglasReparacionCampoNoPedidoTests'),
    'campo_multicolumna_retirable': (SS, "        if not named or len(supporting) != 1 or supporting[0][0].get('columns') != [qualified]:\n",
                                     "        if not named or len(supporting) != 1:\n", 'ReglasReparacionCampoNoPedidoTests'),
    'barrera_ignora_permiso': (SS, "    columns = [name for name in (failed_query.get('columns') or []) if name not in set(allowed_removals or ())]\n",
                               "    columns = list(failed_query.get('columns') or [])\n", 'ReglasReparacionCampoNoPedidoTests'),
    'issues_no_transmitidos': (SV, '        error.operation_issues = unresolved_issues\n', '        error.operation_issues = []\n',
                               'ReglasReparacionCampoNoPedidoTests'),
    'plan_de_salida_no_registrado': (TS, '            object.__setattr__(result, "_requested_output", payload.get("requested_output"))\n',
                                     '            object.__setattr__(result, "_requested_output", None)\n',
                                     'ReglasReparacionCampoNoPedidoTests'),
    # Síntesis configurable (llm_config 'synthesis').
    'sintesis_inicial_con_modelo_fijo': ('backend/app/services/synthesis_service.py',
                                         '            **request_options("synthesis"),\n            instructions=SYNTHESIS_SYSTEM_PROMPT,\n',
                                         '            model=SYNTHESIS_MODEL,\n            instructions=SYNTHESIS_SYSTEM_PROMPT,\n',
                                         'ReglasModeloSintesisTests'),
    'correccion_de_sintesis_con_modelo_fijo': ('backend/app/services/synthesis_service.py',
                                               '                    **request_options("synthesis"),\n                    instructions=SYNTHESIS_SYSTEM_PROMPT,\n',
                                               '                    model=SYNTHESIS_MODEL,\n                    instructions=SYNTHESIS_SYSTEM_PROMPT,\n',
                                               'ReglasModeloSintesisTests'),
    'revisor_con_modelo_de_sintesis': ('backend/app/services/synthesis_service.py',
                                       '                model=SYNTHESIS_MODEL,\n                instructions=self.RETRIEVAL_REVIEW_PROMPT,\n',
                                       '                **__import__("backend.app.core.llm_config", fromlist=["x"]).request_options("synthesis"),\n'
                                       '                instructions=self.RETRIEVAL_REVIEW_PROMPT,\n', 'ReglasModeloSintesisTests'),
    # V1 integrado: un paso SQL, una población base (contrato y ciclo de corrección).
    'poblacion_unica_fuera_del_ciclo': (AS, '                if change.mode != "clarify" and len(set(change.execute_scope_ids)) != 1\n',
                                        '                if False\n', 'ReglasPoblacionUnicaPasoTests'),
    'defecto_de_poblacion_sin_los_demas': (AS, '                    raise ValueError(f"{merge_error}\\n{scope_error}") from merge_error\n',
                                           '                    raise\n', 'ReglasPoblacionUnicaPasoTests'),
    'defecto_de_poblacion_ignorado_sin_otros': (AS, '                if scope_error is not None:\n                    raise ValueError(scope_error)\n',
                                                '', 'ReglasPoblacionUnicaPasoTests'),
    'contrato_sin_aclaracion': (AS, 'Las consultas independientes siguen separadas: el planificador las reparte\n',
                                'el planificador las reparte\n', 'ReglasPoblacionUnicaPasoTests'),
}


def main():
    M17.MUTANTS.clear()
    M17.MUTANTS.update(MUTANTS)
    M17.main()


if __name__ == '__main__':
    main()
