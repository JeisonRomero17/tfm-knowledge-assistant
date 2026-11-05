"""Representación acotada de expresiones condicionales para reparación documental."""
import re
from pydantic import BaseModel, Field


class ExplicitBranch(BaseModel):
    condition_sql: str
    result_sql: str


class ExplicitExpression(BaseModel):
    expression_id: int = Field(ge=0, le=127)
    branches: list[ExplicitBranch] = Field(min_length=1, max_length=128)


def compile_explicit_case_repair(generation):
    """Compilar ramas explícitas; no interpretar ni completar reglas de negocio.

    Los marcadores son identificadores aislados __formula_<id>__. Solo pueden
    referir expresiones anteriores; no se admiten CASE/COALESCE libres. En la
    plantilla se conservan únicamente las expresiones de presentación que la
    barrera ya acepta (etiqueta de texto con residuo identidad o COALESCE(col, '<texto>')
    en la proyección principal, sin reutilizar). Las revisiones SQL y
    documentales siguen siendo obligatorias después.
    """
    from backend.app.services.sql_semantic_validator_service import (
        _sql_evidence_tokens, assert_documentary_case_residuals, presentation_expression_starts,
    )
    if not generation.answerable:
        return generation
    if generation.structured_query is not None or generation.sql.strip():
        raise ValueError('La reparación condicional debe usar sql vacío y la plantilla con sus expresiones explícitas.')
    expressions = generation.conditional_expressions
    if not expressions or len(expressions) > 128:
        raise ValueError('Faltan las expresiones condicionales de reparación o exceden el límite.')
    rendered = {}; used = set()

    def substitute(source, presentation=False):
        tokens = _sql_evidence_tokens(source)
        if tokens is None or not tokens or len(tokens) > 20000:
            raise ValueError('Fragmento de reparación condicional vacío, ilegible o fuera de límite.')
        tokens = [token for token in tokens if not token.startswith(('--', '/*'))]
        # Solo la plantilla puede conservar presentación; nunca las ramas.
        allowed = presentation_expression_starts(source)[1] if presentation else set()
        output = []; output_size = 0
        for index, token in enumerate(tokens):
            if token.lower() in ('case', 'coalesce') and index not in allowed:
                raise ValueError('No se admite CASE ni COALESCE libre en la reparación condicional; declara sus ramas explícitas.')
            match = re.fullmatch(r'__formula_(\d+)__', token)
            if match:
                key = int(match.group(1))
                if key not in rendered:
                    raise ValueError('Referencia condicional inexistente, adelantada o cíclica.')
                used.add(key);output.append('(' + rendered[key] + ')')
                output_size += len(rendered[key])
                if output_size > 200000:
                    raise ValueError('La expansión de reparación excede el límite de tamaño.')
            elif '__formula_' in token:
                raise ValueError('El marcador condicional debe ser un identificador aislado, fuera de literales.')
            else:
                # Conservar prefijos PostgreSQL de cadenas escapadas.
                if output and output[-1] in ('E', 'e') and token.startswith("'"):
                    output[-1] += token
                else:
                    output.append(token)
        return ' '.join(output)

    for expression in expressions:
        if expression.expression_id in rendered:
            raise ValueError('Identificador de expresión condicional duplicado.')
        pieces = []
        for branch in expression.branches:
            condition = substitute(branch.condition_sql)
            result = substitute(branch.result_sql)
            pieces.append('WHEN (' + condition + ') THEN (' + result + ')')
        rendered[expression.expression_id] = 'CASE ' + ' '.join(pieces) + ' ELSE NULL END'
        if len(rendered[expression.expression_id]) > 200000:
            raise ValueError('La expresión compilada excede el límite de tamaño.')
    sql = substitute(generation.sql_template, presentation=True)
    if used != set(rendered):
        raise ValueError('La reparación incluye expresiones no utilizadas.')
    if len(sql) > 200000:
        raise ValueError('La reparación condicional compilada excede el límite de tamaño.')
    assert_documentary_case_residuals(sql)
    from backend.app.models.sql_models import SQLGenerationResult
    result = SQLGenerationResult(answerable=True, structured_query=None, sql=sql,
        tables_used=generation.tables_used, explanation=generation.explanation)
    print('[SQL EXPLICIT REPAIR]', {'expression_count':len(expressions)})
    return result
