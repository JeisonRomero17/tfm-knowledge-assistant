"""Reproducción local del fallo de preparación de d05d7ef08825 (sin LLM).

El intérprete simulado devuelve las dos decisiones registradas (la original y
su corrección) y se recorre AnalysisStateService.resolve real. Se registra:
qué cita rechaza normalize_evidence_quote, el mensaje que recibe el intento de
corrección y las citas continuas válidas y concatenaciones inválidas.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script> <salida.json>
"""
import contextlib
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, '.')
from backend.app.services.analysis_state_service import (  # noqa: E402
    AnalysisChange, AnalysisStateService, normalize_evidence_quote,
)
from backend.app.services.literal_quote_service import USER_TEXT, find_literal  # noqa: E402

QUESTION = ("Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por cada "
            "agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar».")
SCOPE = {"scope_id": "scope_cobalto_cases_high_sla_breach_by_agent", "domain": "cobalto", "entity": "support.cases"}


def decision(population, priority, sla, output):
    return {"mode": "new", "message": None, "scopes": [{**SCOPE, "changes": [
        {"action": "set", "key": "population", "statement": "Casos de soporte de Cobalto.", "origin": "user",
         "evidence_quote": population, "kind": "membership"},
        {"action": "set", "key": "priority", "statement": "Casos con prioridad HIGH.", "origin": "user",
         "evidence_quote": priority, "kind": "membership"},
        {"action": "set", "key": "sla_rule", "statement": "Casos que han incumplido su SLA documentado de Cobalto.",
         "origin": "documentation", "evidence_quote": sla, "kind": "membership"},
        {"action": "set", "key": "agent_assignment",
         "statement": "Casos por agente asignado, incluyendo los casos sin agente como «Sin asignar».",
         "origin": "user", "evidence_quote": output, "kind": "output"}]}],
        "execute_scope_ids": [SCOPE["scope_id"]]}


# Registro de la ejecución real (trace d05d7ef08825).
ORIGINAL = decision("¿cuántos casos de prioridad HIGH han incumplido su SLA por cada agente asignado?",
                    "casos de prioridad HIGH", "han incumplido su SLA",
                    "por cada agente asignado; Muestra el nombre del agente e incluye los casos sin agente como "
                    "«Sin asignar»")
CORRECTED = decision("casos de prioridad HIGH han incumplido su SLA por cada agente asignado", "prioridad HIGH",
                     "han incumplido su SLA",
                     "por cada agente asignado; incluye los casos sin agente como «Sin asignar»")


def literal(quote):
    found = find_literal(quote, QUESTION, USER_TEXT)
    return {'quote': quote, 'literal': found is not None, 'span': found}


def run_resolve():
    replies = [ORIGINAL, CORRECTED]
    calls = []

    def parse(**kwargs):
        calls.append(kwargs)
        if kwargs['text_format'] is not AnalysisChange:
            raise AssertionError('Se esperaba solo el intérprete: el fallo ocurre antes de la revisión.')
        return SimpleNamespace(output_parsed=AnalysisChange.model_validate(replies.pop(0)))
    service = AnalysisStateService(SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse))), 'mock')
    log, error = io.StringIO(), None
    with contextlib.redirect_stdout(log):
        try:
            service.resolve(QUESTION, {'turns': []}, {'cobalto': {'sql': {'configured': True}}})
        except ValueError as exc:
            error = str(exc)
    correction = calls[1]['input'][-1]['content'] if len(calls) > 1 else None
    return {'model_calls': len(calls), 'final_error': error,
            'correction_message': correction,
            'correction_message_names_the_key': bool(correction and 'agent_assignment' in correction),
            'correction_message_shows_the_rejected_quote': bool(
                correction and 'por cada agente asignado; Muestra' in correction.split('El backend rechazó', 1)[-1]
                .split('La pregunta ACTUAL', 1)[0]),
            'log': [line for line in log.getvalue().splitlines() if line.startswith('[ANALYSIS STATE]')]}


report = {
    'quotes_original': {change['key']: literal(change['evidence_quote']) for change in ORIGINAL['scopes'][0]['changes']},
    'quotes_corrected': {change['key']: literal(change['evidence_quote']) for change in CORRECTED['scopes'][0]['changes']},
    'continuous_valid': [literal(q) for q in (
        "por cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar»",
        "por cada agente asignado",
        "Muestra el nombre del agente",
        "incluye los casos sin agente como «Sin asignar»")],
    'concatenations_invalid': [literal(q) for q in (
        "por cada agente asignado; Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar»",
        "por cada agente asignado; incluye los casos sin agente como «Sin asignar»",
        "por cada agente asignado. Muestra el nombre del agente",
        "por cada agente asignado incluye los casos sin agente",
        "Muestra el nombre del agente; incluye los casos sin agente como «Sin asignar»")],
    'resolve': run_resolve(),
}
try:
    normalize_evidence_quote(ORIGINAL['scopes'][0]['changes'][3]['evidence_quote'], QUESTION)
except ValueError as exc:
    report['normalize_error_text'] = str(exc)
Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
print(json.dumps(report, ensure_ascii=False, indent=1))
