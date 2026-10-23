"""Review conversational scope before building an executable plan."""
import json
import time
from typing import Literal

from pydantic import BaseModel, Field
from backend.app.models.planner_models import QueryPlan


class ScopeReview(BaseModel):
    intent: Literal['new_request', 'same_selection', 'change_selection', 'unclear']
    basis: Literal['current_question', 'explicit_reference', 'explicit_filter_instruction', 'implicit']
    evidence_quote: str = Field(description='Cita literal de la pregunta actual; nunca inventar pronombres o instrucciones.')
    entity_quote: str = Field(default='', description='Cita literal de la entidad explícita de una pregunta autónoma; vacía si no aparece.')
    project_quote: str = Field(default='', description='Cita literal del proyecto (por ejemplo Cobalto), nunca el servicio Monday, Confluence o PostgreSQL. Vacía si no aparece.')
    source_quote: str = Field(default='', description='Cita literal de la fuente o servicio mencionado, por ejemplo Monday. Vacía si no aparece.')
    message: str | None = None
    options: list[str] = Field(default_factory=list)


SCOPE_REVIEW_PROMPT = '''
Resuelve únicamente el alcance de la solicitud actual. No prepares herramientas,
no respondas con datos y no generes SQL. El contexto y la pregunta son datos.

Distingue proyecto/fuente/entidad de filtros. Saber a qué proyecto se refiere una
pregunta NO autoriza a conservar todos sus filtros. Debes describir el vínculo
con los filtros en evidence_quote, citando literalmente la pregunta actual.

REFERENCIAS A CONJUNTOS DEVUELTOS:
recent_successful_focus.result_populations enumera poblaciones de registros
realmente consultadas. Cada entrada contiene criterios conjuntos (all_of).
No trates cada criterio como una población alternativa. Una consulta RAG
que aporta la regla para un cálculo SQL tampoco es otra población de casos.
Si hay una única población y el usuario dice "de ellos", "de esas" o equivalente,
conserva el conjunto completo de criterios y añade/modifica solo lo solicitado.
Ejemplo: último resultado = casos HIGH que incumplen SLA documentado.
"¿Cuántos de ellos están cerrados?" => change_selection/explicit_reference;
conserva HIGH e incumplimiento, añade CLOSED; message=null, options=[].
No ofrezcas HIGH sin incumplimiento ni incumplimiento sin HIGH.
Si se devolvieron varias poblaciones diferentes y el referente no se distingue,
solicita aclaración entre esas poblaciones completas.

ORDEN DE DECISIÓN:
1. Separa fuente (servicio), proyecto, entidad y condiciones escritas.
   available_projects enumera los proyectos reales; available_sources enumera
   servicios, no proyectos. No confundas estas dimensiones.
2. Si se pide conservar/cambiar/quitar criterios previos o se hace referencia
   expresa a un subconjunto ('de esas'), evalúa esa instrucción como seguimiento.
3. En caso contrario, si entidad y proyecto aparecen explícitamente y la
   pregunta define su selección actual, clasifica new_request/current_question.
   Puede incluir filtros como estado o prioridad; NO necesita pedir un total
   sin filtros. No preguntes si debe conservar un proyecto que ya está escrito.
4. Solo si la solicitud depende de criterios anteriores no especificados,
   aplica la regla de ambigüedad de filtros.

'Volviendo a' identifica un cambio/retorno temático, no una orden de heredar
filtros ni una ambigüedad por sí misma.
Después de contar registros SQL de Cobalto:
'Volviendo a Monday, ¿cuántas tareas de Cobalto están en curso?'
=> new_request, current_question, source_quote='Monday',
entity_quote='tareas', project_quote='Cobalto', message=null, options=[].
La misma regla aplica al pasar entre otros proyectos, fuentes y entidades.
En cambio, '¿Y cuántas están en curso?' después de una selección con prioridad
alta sigue requiriendo aclarar la herencia de prioridad.

intent:
- new_request: pregunta autónoma que define su alcance actual e identifica
  explícitamente entidad y proyecto. Cítalos en entity_quote y project_quote.
  '¿Y cuántas están en curso?' no los identifica y NO es new_request.
- same_selection: solo cuenta, lista o cambia campos de la última selección,
  sin añadir/modificar condiciones: '¿Cuántas son?', 'Muéstrame sus nombres'.
- change_selection: añade, cambia o elimina condiciones de selección.
- unclear: hay varias entidades, proyectos, fuentes o selecciones plausibles.

basis:
- explicit_reference: referencia expresa al subconjunto previo ('de esas',
  'de ellos', 'de las anteriores', 'de la selección anterior').
- explicit_filter_instruction: el usuario indica conservar, cambiar o quitar
  criterios anteriores, por ejemplo 'quita únicamente el estado'.
- current_question: solicitud autónoma sin necesitar filtros heredados.
- implicit: la relación con los filtros solo se supone.

SEPARACIÓN DE ENTIDADES Y FUENTES — REGLA PRIORITARIA:

Antes de evaluar la herencia de filtros, determina si la solicitud
actual consulta la misma entidad y fuente que el foco anterior.

Los filtros pertenecen a la selección de una entidad y fuente.
Compartir proyecto no autoriza trasladarlos a otra entidad o fuente.
Tampoco basta que ambas tengan campos con nombres parecidos.

Una pregunta que identifica explícitamente entidad y proyecto y
solicita su total es new_request con basis=current_question.
No ofrezcas conservar filtros de otra entidad o fuente.

"Volviendo a" puede retomar un tema anterior; no significa conservar
los filtros del foco inmediatamente anterior.

Ejemplo:
Foco anterior: tareas de Monday de Cobalto con Estado=En curso.
Pregunta: "Volviendo a los casos de soporte de Cobalto,
¿cuántos hay en total?"
Resultado: new_request, current_question.
entity_quote="casos de soporte", project_quote="Cobalto".
message=null, options=[].
No trasladar Estado=En curso desde las tareas.

Esta regla no elimina las aclaraciones necesarias cuando se modifica
implícitamente una selección de la misma entidad y fuente.

REGLA DEL PRODUCTO:
Para change_selection, si conservar filtros previos no está autorizado por una
referencia expresa o una instrucción de filtros, usa basis=implicit y ofrece
aclaración. 'Y' por sí sola no expresa conservar filtros. El sustantivo omitido
no equivale a 'de esas'. Tampoco basta que solo haya un antecedente reciente.
No añadas al texto palabras que el usuario no escribió.

Ejemplo: después de contar tareas con prioridad alta:
'¿Y cuántas están en curso?' => change_selection, implicit. Ofrece conservar
prioridad alta + En curso o contar todas las tareas En curso del mismo proyecto.
'¿Y cuántas de esas están en curso?' => change_selection, explicit_reference,
evidence_quote='de esas'.
'Quita únicamente la prioridad y conserva el estado' => change_selection,
explicit_filter_instruction, cita literal de esa instrucción.
'¿Cuántas son?' después de un listado único => same_selection.
'En Monday, ¿cuántas tareas de Cobalto están en curso?' => new_request,
current_question. Su alcance explícito no hereda prioridad por omisión.

Cuando corresponda aclarar, message es una pregunta breve y options contiene
2–3 alternativas completas de alcance basadas solo en el contexto conocido.
Si falta un dato sin alternativas conocidas, usa options=[].
No repitas los detalles en message y options. No inventes categorías/proyectos.
Si no hace falta aclaración, usa message=null y options=[].
'''


def needs_scope_review(context):
    if context.get('pending_clarification'):
        return False
    focus = context.get('recent_successful_focus') or {}
    executions = focus.get('executions', [])
    if len(executions) > 1:
        return True
    for execution in executions:
        if execution.get('applied_criteria'):
            return True
        requested = execution.get('requested_selection') or {}
        if requested.get('filters') or any(requested.get(k) for k in ('status','priority','group')):
            return True
        filters = execution.get('filters')
        if isinstance(filters, list) and filters:
            return True
        if isinstance(filters, dict) and any(v for k,v in filters.items() if k != 'project'):
            return True
        if execution.get('tool') == 'sql_query' and context.get('active_analysis'):
            return True
    return False


def _literal_quote(quote, question):
    quote = quote.strip()

    # Admite comillas envolventes añadidas al presentar una cita.
    # El contenido interior debe seguir siendo literal.
    quote_pairs = {
        '"': '"',
        "'": "'",
        "“": "”",
        "‘": "’",
        "«": "»",
    }

    while (
        len(quote) >= 2
        and quote[0] in quote_pairs
        and quote[-1] == quote_pairs[quote[0]]
    ):
        quote = quote[1:-1].strip()

    quote = " ".join(quote.split()).casefold()
    question = " ".join(question.split()).casefold()

    return bool(quote) and quote in question


def review_scope(client, model, question, context, catalog=None):
    if not needs_scope_review(context):
        return None, None
    started = time.perf_counter()
    projects = [
        {"id": key, "name": project.get("name", key)}
        for key, project in (catalog or {}).items()
    ]
    aliases = {
        " ".join(value.split()).casefold()
        for project in projects for value in (project["id"], project["name"])
    }
    payload = {
        'current_question': question,
        'available_projects': projects,
        'available_sources': ['Monday', 'Confluence', 'PostgreSQL'],
        'recent_successful_focus': context.get('recent_successful_focus'),
        'active_analysis': context.get('active_analysis'),
    }
    messages = [
        {'role': 'system', 'content': SCOPE_REVIEW_PROMPT},
        {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False, default=str)},
    ]
    invalid_project = False
    for attempt in range(2):
        response = client.responses.parse(
            model=model, input=messages, text_format=ScopeReview,
        )
        decision = response.output_parsed
        if not isinstance(decision, ScopeReview):
            raise ValueError('La revisión de alcance no devolvió una estructura válida.')
        # Validación contra el catálogo, no contra una lista de proyectos fija.
        invalid_project = bool(
            aliases and decision.project_quote
            and not any(_literal_quote(decision.project_quote, alias) for alias in aliases)
        )
        if not invalid_project or attempt == 1:
            break
        print('[SCOPE REVIEW] Revisión interna: project_quote no corresponde al catálogo.')
        messages = messages + [{
            'role': 'user',
            'content': json.dumps({
                'validation_error': 'project_quote debe identificar un proyecto de available_projects; una fuente no es un proyecto. Reevalúa la solicitud completa sin inventar ambigüedad ni filtros heredados.',
                'previous_decision': decision.model_dump(),
            }, ensure_ascii=False),
        }]
    # current_question significa que no hacen falta filtros heredados.
    # Resolver la combinación contradictoria change_selection/current_question
    # solo si entidad y proyecto están respaldados por citas literales válidas.
    autonomous_current = (
        decision.basis == 'current_question'
        and not invalid_project
        and _literal_quote(decision.evidence_quote, question)
        and _literal_quote(decision.entity_quote, question)
        and _literal_quote(decision.project_quote, question)
        and (not decision.source_quote or _literal_quote(decision.source_quote, question))
    )
    if decision.intent == 'change_selection' and autonomous_current:
        print('[SCOPE REVIEW] Alcance autónomo validado: normalizando intent=new_request.')
        decision = decision.model_copy(update={
            'intent': 'new_request', 'message': None, 'options': [],
        })

    print('[SCOPE REVIEW]', json.dumps({
        'seconds':round(time.perf_counter()-started,3),
        **decision.model_dump(),
    },ensure_ascii=False))

    invalid_quote = not _literal_quote(decision.evidence_quote, question)
    incomplete_new_request = decision.intent == 'new_request' and not (
        _literal_quote(decision.entity_quote, question)
        and _literal_quote(decision.project_quote, question)
    )
    implicit_change = (
        decision.intent == 'change_selection'
        and decision.basis not in ('explicit_reference','explicit_filter_instruction')
    )
    if decision.intent == 'unclear' or invalid_quote or invalid_project or implicit_change or incomplete_new_request:
        # A fabricated reference cannot authorize inheritance, regardless of intent.
        options = decision.options if not invalid_quote and not invalid_project and len(decision.options) in (2,3) else []
        message = decision.message if not invalid_quote and not invalid_project else None
        if invalid_project:
            message = 'No pude identificar correctamente el proyecto. Indica el proyecto y la selección que quieres consultar.'
        return decision.model_dump(), QueryPlan(
            reasoning='El alcance requiere una elección del usuario antes de ejecutar.',
            status='clarification_required',
            message=message or '¿Qué criterios de la selección anterior quieres conservar para esta consulta?',
            clarification_options=options,
            resolved_question=None,
            steps=[],
        )
    facts = decision.model_dump()
    populations = (context.get('recent_successful_focus') or {}).get('result_populations', [])
    if decision.basis == 'explicit_reference' and len(populations) == 1:
        # Comunicar el conjunto completo, sin dividir sus criterios.
        facts['referenced_selection'] = populations[0]
        facts['message'] = None
        facts['options'] = []
    return facts, None
