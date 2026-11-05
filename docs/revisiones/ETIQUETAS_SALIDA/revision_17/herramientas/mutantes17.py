"""Controles negativos de la revisión 17 (sin red ni LLM).

Cada mutante desactiva UN control en una copia del repositorio (nunca en el
árbol de trabajo) y ejecuta todas las suites una vez (run_all_verificar.py a
través de run_offline.py). Primero se ejecuta la copia SIN mutar (_base): debe
pasar entera, así cualquier fallo de un mutante se debe a su control y no al
entorno de la copia (p. ej. la falta de frontend/src). Además, cada mutante
declara la clase de prueba que debe detectarlo: si sobrevive o solo lo detectan
otras pruebas, se informa.

Uso, desde prototype/ (destino corto: Windows limita la longitud de ruta):
    ..\\.venv\\Scripts\\python.exe -X utf8 docs\\revisiones\\ETIQUETAS_SALIDA\\revision_17\\herramientas\\mutantes17.py . %TEMP%\\m17 [nombre ...]
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

SV = 'backend/app/services/sql_semantic_validator_service.py'
SOPORTE = 'soporte_citas_sql.py'
FACTS = 'backend/app/services/sql_operation_facts_service.py'
# nombre: (archivo, texto original, texto mutado, clase que debe detectarlo)
MUTANTS = {
    'B1_sla_en_revision_criterios': (
        SV, 'if value.get("origin") != "documentation"}', 'if True}', 'R16UnitChecklistRuleTests'),
    'not_implemented_no_bloquea': (
        SV, '                    defect = "not_implemented"\n', '                    defect = None\n',
        'R16UnitChecklistRuleTests'),
    'undetermined_no_bloquea': (
        SV, '                    defect = "undetermined"\n', '                    defect = None\n',
        'R16UnitChecklistRuleTests'),
    'implemented_sin_evidencia_aceptado': (
        SV, 'elif decision.status == "implemented" and (', 'elif False and (', 'R16UnitChecklistRuleTests'),
    'solape_desactivado': (SV, '            if one != two:\n', '            if False:\n', 'R16UnitChecklistRuleTests'),
    'ninguna_unidad_implementada_aceptada': (
        SV, '        if not counts["implemented"]:\n', '        if False:\n', 'R16UnitChecklistRuleTests'),
    'aplicabilidad_previa_sin_contraste_sql': (
        SV, 'if column not in authorized or not ({name, quoted} & code_tokens):', 'if False:', None),
    'seleccion_sin_contraste': (
        SV, 'if not keys or any(key in (item.key, "population", "output") or key not in criteria for key in keys):',
        'if False:', 'R17SelectionApplicabilityTests'),
    'seleccion_acepta_output': (
        SV, 'key in (item.key, "population", "output")', 'key in (item.key, "population")',
        'R17SelectionApplicabilityTests'),
    'revision_documental_no_obligatoria': (
        SV, 'or set(received_documentary) != required_documentary):', 'or False):', None),
    'evidencia_sin_resolver': (
        SV, 'error = resolve_sql_refs(entry.sql_lines, sql)[1] if entry.sql_lines else "sin sql_lines"',
        'error = None', 'R16UnitChecklistRuleTests'),
    'M17_omitidas_como_non_condition': (
        SOPORTE, """                    decision = {'status': 'undetermined', 'evidence_ids': [],
                                'reason': 'omitida en la salida original'}""",
        """                    decision = {'status': 'non_condition', 'evidence_ids': [], 'reason': ''}""", None),
    'M17_sin_desglose_como_non_condition': (
        SOPORTE, """                    decision = {'status': 'undetermined', 'evidence_ids': [],
                                'reason': 'clasificada como condición sin desglose en la salida original'}""",
        """                    decision = {'status': 'non_condition', 'evidence_ids': [], 'reason': ''}""", None),
    # Opción 2: negación vinculada al código examinado.
    'negacion_sin_evidencia_es_defecto_sql': (
        SV, 'linked = bool(decision.evidence_ids) and', 'linked = True or bool(decision.evidence_ids) and',
        'R17NegationEvidenceTests'),
    'negacion_sin_motivo_vinculada': (
        SV, 'linked = bool(decision.evidence_ids) and decision.reason.strip() and not any(',
        'linked = bool(decision.evidence_ids) and not any(', 'R17NegationEvidenceTests'),
    'negacion_sin_evidencia_aceptada': (
        SV, 'defect = "not_implemented" if linked else "not_implemented_without_evidence"',
        'defect = "not_implemented" if linked else None', 'R17NegationEvidenceTests'),
    # Opción 1: inventario de filtros con su contexto lógico.
    'or_aplanado_como_and': (
        FACTS, "return {'or': [self.conjunction(a, b, depth) for a, b in parts]}",
        "return {'and': [self.conjunction(a, b, depth) for a, b in parts]}", 'R17RowFilterInventoryTests'),
    'parentesis_perdidos': (
        FACTS, "return {'group': self.node(start + 1, end - 1, depth + 1)}",
        "return self.node(start + 1, end - 1, depth + 1)", 'R17RowFilterInventoryTests'),
    'not_perdido': (
        FACTS, "return {'not': self.negation(start + 1, end, depth)}", "return self.negation(start + 1, end, depth)",
        'R17RowFilterInventoryTests'),
    'cte_no_consumido_como_consumido': (
        FACTS, "        return False if all(verdict is False for verdict in verdicts) else None",
        "        return True", 'R17RowFilterInventoryTests'),
    'left_join_como_where': (FACTS, "    if 'left' in kind:", "    if False:", 'R17RowFilterInventoryTests'),
    'between_partido': (FACTS, "        elif word == 'and' and between:", "        elif False:",
                        'R17RowFilterInventoryTests'),
    'reconstruccion_dudosa_aceptada': (
        FACTS, "    if any(a >= b for a, b in parts):", "    if False:", 'R17RowFilterInventoryTests'),
    'M17_criterio_rechazado_retirado': (
        SOPORTE, "if not (check.get('key') in documentary and check.get('covered'))]}",
        "if not (check.get('key') in documentary)]}", None),
}


def ignore(directory, names):
    """Copia el backend, las suites, docs y frontend/src; nada más del frontend."""
    skipped = {'.git', '__pycache__', 'node_modules'}
    if Path(directory).name == 'frontend':
        skipped |= {name for name in names if name != 'src'}
    return [name for name in names if name in skipped]


def run(source, target, name, mutation):
    copy = target / name
    if copy.exists():
        shutil.rmtree(copy)
    shutil.copytree(source, copy, ignore=ignore)
    if mutation:
        path, old, new = mutation
        text = (copy / path).read_text(encoding='utf-8')
        assert text.count(old) == 1, (name, text.count(old))
        (copy / path).write_text(text.replace(old, new), encoding='utf-8')
    python = str((source / '..' / '.venv' / 'Scripts' / 'python.exe').resolve())
    done = subprocess.run([python, '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.',
                           'docs/revisiones/E5_R1/herramientas/run_all_verificar.py'],
                          cwd=copy, capture_output=True, text=True, encoding='utf-8', errors='replace')
    output = done.stdout + done.stderr
    (target / f'{name}.log').write_text(output, encoding='utf-8')
    shutil.rmtree(copy)
    # «FAIL: test_x (modulo.Clase.test_x) [subprueba]»: se toman clase y prueba.
    failing = sorted({'.'.join(path.split('.')[-2:])
                      for path in re.findall(r'^(?:FAIL|ERROR): \w+ \(([\w.]+)\)', output, re.M)})
    summary = ' '.join(line for line in output.splitlines() if line.startswith(('Ran ', 'OK', 'FAILED')))
    return done.returncode, failing, summary


def main():
    source, target = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
    target.mkdir(parents=True, exist_ok=True)
    names = sys.argv[3:] or list(MUTANTS)
    code, failing, summary = run(source, target, '_base', None)
    print('_base | exit', code, '|', summary)
    if code:
        print('La copia sin mutar falla: el entorno de la copia no es fiable.', failing[:10])
        sys.exit(2)
    survivors = []
    for name in names:
        path, old, new, expected = MUTANTS[name]
        code, failing, summary = run(source, target, name, (path, old, new))
        caught_by_expected = expected is None or any(item.startswith(expected + '.') for item in failing)
        verdict = ('detectado' if code and caught_by_expected else
                   'detectado por otras pruebas' if code else 'SOBREVIVE')
        if verdict != 'detectado':
            survivors.append(name)
        print(name, '| exit', code, '|', summary, '|', verdict)
        for item in failing[:8]:
            print('   ', item)
        if len(failing) > 8:
            print('    … y', len(failing) - 8, 'más')
    print('Sin detectar por su prueba:', survivors or 'ninguno')
    sys.exit(1 if survivors else 0)


if __name__ == '__main__':
    main()
