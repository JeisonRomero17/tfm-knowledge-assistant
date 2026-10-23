import copy
from backend.app.services.conversation_clarification_service import ScopeClarificationRequired

import json
from typing import Literal
from backend.app.core.schema_registry import SCHEMA_REGISTRY
from pydantic import BaseModel, Field
import re
from decimal import Decimal
from backend.app.services.performance_service import measure_stage
from backend.app.services.selection_criteria_service import (
    PRESENTATION_KEYS, normalize_legacy_selection,
)

def numeric_values(text):
    return {
        Decimal(value.replace(",", "."))
        for value in re.findall(
            r"(?<!\w)[+-]?\d+(?:[.,]\d+)?(?!\w)",
            text or "",
        )
    }


def validate_numeric_change(previous, operation, quote):
    old_values = numeric_values(
        (previous or {}).get("statement")
    )

    quoted_values = numeric_values(quote)

    if operation.action == "remove":
        # Eliminar un criterio no exige repetir su umbral.
        # La cita literal y la revisión del alcance verifican la petición.
        return

    new_values = numeric_values(
        operation.statement
    )

    added = new_values - old_values
    removed = old_values - new_values

    if added - quoted_values:
        raise ValueError(
            "El cambio propone valores numéricos no presentes "
            "en su cita de la solicitud actual."
        )

    if removed and not added:
        raise ValueError(
            "El cambio elimina un valor numérico vigente sin "
            "sustituirlo por otro valor explícito. Si solo se pide "
            "listar o cambiar la presentación, devuelve changes=[] "
            "para ese ámbito y conserva todos los criterios."
        )
    
class CriterionChange(BaseModel):
    action: Literal["set", "remove"]
    key: str = Field(min_length=1)
    statement: str | None
    origin: Literal["user", "documentation"] = Field(
        description=(
            "Procedencia del criterio, no de los datos consultados. "
            "Usar user para la población y las condiciones solicitadas "
            "por el usuario, incluidos conteos generales. "
            "Usar documentation únicamente cuando el criterio requiere "
            "obtener de documentos una regla, umbral o fórmula para "
            "seleccionar registros o realizar el cálculo. "
            "El catálogo y el esquema SQL no son evidencia documental."
        )
    )
    evidence_quote: str = Field(min_length=1)


class ScopeChange(BaseModel):
    scope_id: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    entity: str = Field(min_length=1)
    changes: list[CriterionChange]


class AnalysisChange(BaseModel):
    mode: Literal["new", "follow_up", "clarify"]
    message: str | None
    scopes: list[ScopeChange]
    execute_scope_ids: list[str]

class AnalysisStateReview(BaseModel):
    valid: bool
    errors: list[str]

STATE_REVIEW_PROMPT = """
Revisa exclusivamente los criterios de selección de las poblaciones SQL.
No evalúes la cobertura del plan completo ni generes SQL.

Entradas:
- current_question: subconsulta SQL actual, aislada por el Planner.
- previous_analysis: estado anterior, si existe.
- candidate_analysis: estado propuesto después de aplicar los cambios.
- sql_capabilities: entidades y tablas autorizadas.
- available_sources: fuentes disponibles por proyecto.

SUSTITUCIONES EXPLÍCITAS DEL USUARIO:

El usuario puede sustituir un valor o una regla documental para
su análisis actual. Si lo solicita explícitamente, es válido
reemplazar el criterio anterior y cambiar su origin de
documentation a user.

El valor proporcionado por el usuario no requiere respaldo documental.
Su respaldo es la cita literal de la solicitud actual.

No rechaces una sustitución solamente porque:
- difiere de la documentación;
- cambia origin=documentation por origin=user;
- el criterio anterior utilizaba evidencia documental.

La sustitución modifica exclusivamente lo solicitado.
Conserva las demás restricciones y las partes del cálculo que
el usuario no haya cambiado.

Por ejemplo, sustituir un umbral documental por un número de horas
indicado por el usuario cambia ese umbral. No cambia por sí mismo
la prioridad, los estados, las fechas utilizadas ni la definición
de tiempo transcurrido.

La evidencia documental histórica puede seguir respaldando las
partes no modificadas del cálculo. No debe imponer nuevamente
el valor que el usuario sustituyó.

Esta operación modifica el análisis, no los documentos originales.

PRESENTACIÓN HEREDADA:

Si el estado anterior contiene preferencias de presentación,
no las interpretes como filtros de selección.
Su presencia no justifica rechazar una modificación válida
de los criterios de población.

INFORME DE ERRORES:

Incluye en errors únicamente incompatibilidades reales.
No incluyas observaciones que afirmen que un criterio es correcto
o que no existe error sobre él.

Comprueba:
1. Que las entidades propuestas estén disponibles en sql_capabilities.
2. Que los criterios correspondan a la población SQL solicitada.
3. Que no se incorporen condiciones de solicitudes independientes.
4. Que los criterios nuevos o modificados tengan respaldo en la
   solicitud actual.
5. Que un seguimiento conserve las restricciones no modificadas
   y aplique las condiciones nuevas solicitadas explícitamente.
6. Que origin distinga criterios del usuario de reglas que necesitan
   recuperarse de documentación.

   SEGUIMIENTOS QUE RESTRINGEN EL CONJUNTO:

Un seguimiento puede añadir un filtro a la población vigente.
No necesita definir una población nueva independiente ni repetir
el proyecto, la entidad o las restricciones anteriores.

Expresiones como "de ellos", "de esos" o "entre los anteriores"
identifican el conjunto previo. Una condición adicional restringe
ese conjunto, conservando los demás criterios.

Pedir cuántos elementos cumplen una condición nueva no es solamente
un cambio de presentación: requiere incorporar esa condición
a la selección.

Ejemplo general:
- Estado anterior: población con una prioridad y una regla vigentes.
- Solicitud: "¿Cuántos de ellos están cerrados?"
- Cambio válido: añadir el criterio de estado cerrado.
- Conservación obligatoria: población, prioridad y regla anteriores.

COMPOSICIÓN DE CRITERIOS:

Evalúa conjuntamente todos los criterios del scope.
Las restricciones compatibles de distintas keys se aplican
simultáneamente.

La key population no necesita repetir los filtros almacenados
en otras keys, como status, priority o una regla de comparación.
No rechaces un filtro por estar separado de population.

Antes de informar que falta una condición, comprueba si ya está
representada en cualquiera de los criterios del estado propuesto.

Rechaza la eliminación de un filtro explícitamente solicitado
cuando la solicitud actual no autorice eliminarlo.

EVIDENCIA:
Lee evidence_quote junto con current_question.
Una cita puede respaldar varios criterios si contiene explícitamente
la entidad y las condiciones correspondientes. No la rechaces solamente
por abarcar toda una subconsulta SQL.

No afirmes que falta respaldo para una condición que aparece
explícitamente aplicada a esa entidad en la solicitud actual.

Los criterios heredados pueden conservar citas de turnos anteriores.
No exijas que sus citas aparezcan en current_question si el usuario
no está modificando esos criterios.

DEPENDENCIAS DOCUMENTALES:
Distingue entre:
- Preguntar por una regla documental de manera independiente.
- Solicitar seleccionar o calcular registros aplicando esa regla.

En el segundo caso, la regla debe representarse como un criterio
origin=documentation. Su valor, fórmula y campos necesarios pueden
estar pendientes de recuperación y resolución.

No rechaces ese criterio por no contener todavía el umbral,
la fórmula SQL o la definición documental completa del incumplimiento.
Tampoco inventes esos detalles. Su disponibilidad se comprobará
posteriormente con la documentación y el esquema real.

Por ejemplo, contar registros de prioridad HIGH que incumplen
un objetivo documental admite:
- población solicitada: origin=user;
- prioridad HIGH: origin=user;
- incumplimiento del objetivo documental: origin=documentation.

CONTEXTO:
Compartir conversación, proyecto o entidad no obliga a heredar filtros.
Una solicitud autosuficiente puede iniciar un análisis nuevo dentro
del mismo chat. Un seguimiento conserva lo que no modifica.
Comprueba la población resultante, no solamente la etiqueta del modo.

ALCANCE:
No exijas pasos de Monday, pasos RAG, dependencias del plan
ni campos adicionales dentro de este estado.
No conviertas preferencias de presentación en filtros de población.

Devuelve valid=true y errors=[] cuando los criterios sean compatibles
con la solicitud y el esquema disponible.

Si existe un error, devuelve valid=false. Para cada error identifica
scope_id, key, el criterio incorrecto y la parte concreta de la solicitud
o del estado anterior que demuestra la incompatibilidad.
No propongas eliminar condiciones explícitamente solicitadas.

ELIMINACIÓN EXPLÍCITA DE FILTROS:

Conservar las restricciones heredadas aplica únicamente a las que
el usuario NO haya pedido quitar o sustituir.

Una solicitud como "quita el filtro de prioridad" autoriza eliminar
la prioridad heredada. No necesita repetir su valor anterior.

Distingue la entidad base de sus filtros. Eliminar una condición
no cambia por sí mismo el dominio ni la entidad del scope.

Si population mezcla la entidad base con el filtro eliminado,
es válido sustituir su statement por la población sin ese filtro.
Evalúa el significado del conjunto completo de criterios, no solo
el nombre de la key.

Rechaza un candidato que mantenga el filtro expresamente eliminado,
aunque ese filtro estuviera autorizado en turnos anteriores.

COMPARACIÓN CALCULADA POR EL BACKEND:

selection_changes describe las diferencias reales entre previous_analysis
y candidate_analysis por scope: removed, added, modified y unchanged_keys.
No son instrucciones del usuario ni acreditan por sí mismas autorización.
Comprueba la autorización de los cambios con current_question.

candidate_analysis contiene la selección resultante que se ejecutaría.
Un criterio de removed ya no está en esa selección. No afirmes que sigue
aplicándose solo porque aparece en previous_analysis. Comprueba también
si su restricción quedó repetida dentro de otro criterio del candidato.

Una key de unchanged_keys conserva su criterio y su origin anteriores.
No informes un cambio de procedencia para ella ni exijas una nueva
sustitución documental cuando el usuario pide conservarla.

Los criterios existentes origin=user siguen siendo del usuario hasta
que solicite modificarlos. No deduzcas su origin del nombre de la regla.

Evalúa si el candidato representa la eliminación solicitada sin perder
las demás restricciones. Rechaza cambios no autorizados u omisiones reales.
""".strip()

STATE_SYSTEM_PROMPT = """
Interpreta únicamente la solicitud actual y sus cambios de criterios.
No generes SQL ni respondas la consulta.

mode=new: pregunta independiente; inicia otro análisis.
mode=follow_up: continúa el análisis vigente, incluido un cambio de
criterio. Usa active_analysis como base, no vuelvas al alcance de
un turno anterior del historial.
mode=clarify: antecedente o modificación ambiguos. Solicita aclaración.
mode=follow_up requiere que active_analysis contenga al menos
un scope vigente. Si active_analysis está vacío o no tiene scopes,
no existe un análisis SQL que continuar.

El historial documental y documentary_context permiten identificar
una regla, pero no constituyen un análisis SQL previo.

Si el usuario pide aplicar esa regla a una población identificada
en la solicitud actual y no existe un análisis SQL vigente, usa
mode=new. Define la población y los filtros explícitos; registra
la regla solicitada como origin=documentation sin inventar su valor.

Si faltan datos para identificar la población o la regla y el
contexto no los resuelve, solicita aclaración.

Determina primero si la solicitud actual necesita un antecedente.

Una pregunta que define por sí misma el proyecto, la población y
la operación solicitada, sin referirse al análisis anterior, inicia
mode=new aunque consulte el mismo proyecto o entidad.

En mode=new, construye los ámbitos y criterios únicamente con la
solicitud actual. No heredes restricciones, campos de salida ni
evidencia del análisis anterior.

Usa mode=follow_up cuando la solicitud se refiera a resultados o
criterios anteriores, o pida modificarlos o conservarlos.
La coincidencia de proyecto o entidad no basta para considerarla
un seguimiento.

Si la solicitud requiere consultar datos operacionales disponibles
en sql_domains, representa esa población en scopes e incluye su
scope_id en execute_scope_ids. Un conteo total también requiere SQL.

recent_user_questions contiene antecedentes, no la tarea actual.
La tarea que debes interpretar es exclusivamente current_question.

Cada scope representa una población SQL de un dominio y una entidad.
Los scopes de este servicio representan exclusivamente poblaciones
consultables mediante PostgreSQL.

sql_capabilities describe las entidades disponibles en PostgreSQL
mediante las tablas autorizadas y sus descripciones. Que un dominio
aparezca en sql_domains no significa que cualquier entidad del proyecto
esté disponible en SQL.

Crea un scope únicamente si la población solicitada corresponde a
los datos descritos en sql_capabilities. No inventes tablas ni asumas
que los elementos de otras fuentes están replicados en PostgreSQL.

Las tareas, tableros y columnas de Monday se consultan mediante Monday.
Una solicitud exclusivamente sobre Monday no requiere scopes SQL:
en mode=new devuelve scopes=[] y execute_scope_ids=[].

En consultas combinadas, descompón primero la solicitud en subconsultas
según la entidad y la información que solicita cada una.

Representa en scopes únicamente las poblaciones SQL. No incorpores
métricas, filtros ni solicitudes que pertenecen a Monday o Confluence.

Cada condición modifica exclusivamente la población a la que se refiere.
Compartir proyecto o términos como prioridad, estado o fecha no permite
trasladar condiciones entre entidades o fuentes.

Una solicitud documental independiente no es un filtro de la población
SQL. Incorpora una regla documental como criterio SQL únicamente cuando
el usuario solicite aplicarla para seleccionar o calcular registros.

El Planner debe completar también las subconsultas de otras fuentes.
Los scopes SQL no representan necesariamente toda la pregunta.

Asigna scope_id estable y reutilízalo en los seguimientos.
Separa dominios o entidades diferentes en scopes diferentes.
Para consultas sin población SQL, scopes puede estar vacío.
execute_scope_ids identifica qué scopes necesitan SQL en esta solicitud.
Puedes conservar scopes y no ejecutarlos si solo se pide una explicación.

Cada criterio tiene una key estable dentro de su scope y una statement
completa, autosuficiente, sin referencias a otros turnos. Separa criterios
modificables independientemente, como población, estado, prioridad,
fechas y regla de comparación. No conviertas campos de salida en filtros.

En un seguimiento devuelve SOLO las modificaciones explícitas del usuario:
- set para agregar o sustituir una key;
- remove para quitar una key por petición explícita.
Para quitar una key existente, usa action=remove y statement=null.
No uses action=set con statement=null: set requiere una definición no vacía.
Pedir conservar un criterio no requiere emitir set: se mantiene por código.

Los criterios no mencionados se conservan por código. No los vuelvas a
emitir. Cambiar un umbral no elimina ni amplía el filtro de estado.
Reutiliza la key del criterio sustituido; no crees otra key incompatible.
Pedir un listado o nuevos identificadores no cambia los filtros.

Cada criterio inicial requiere evidence_quote: una cita literal
de la solicitud actual que respalde específicamente ese criterio.

Separa la autorización actual de la regla documental referenciada:
evidence_quote SIEMPRE procede de current_question, también para
origin=documentation. El historial y documentary_context identifican
la regla, pero nunca son una fuente válida para evidence_quote.
Ejemplo: current_question="Aplica esa regla a los casos de soporte de
Cobalto con prioridad HIGH. ¿Cuántos incumplen el SLA documentado?"
define population="Casos de soporte de Cobalto", priority="Prioridad HIGH"
y sla_rule="Casos que incumplen el SLA documentado".
Sus citas actuales pueden ser "casos de soporte de Cobalto",
"con prioridad HIGH" y "¿Cuántos incumplen el SLA documentado?".
No copies como cita la pregunta documental anterior. No agregues HIGH
ni incumplimiento a population: deben ser criterios independientes.
La ausencia de una cita válida en tu propuesta es un error de extracción,
no una ambigüedad del usuario si la petición actual ya expresa el criterio.

Los mensajes de aclaración son para el usuario: no menciones
active_analysis, scope_id, evidence_quote ni nombres internos.

Incluye suficiente contexto para identificar la entidad y la
subconsulta a la que pertenece la condición. No uses palabras
aisladas compartidas por varias subconsultas ni la pregunta completa
como respaldo indiscriminado de todos los criterios.

No inventes citas ni las abrevies mediante puntos suspensivos.
Si una condición pertenece a otra entidad o subconsulta, no la
incorpores como criterio de esta población SQL.

En mode=follow_up, cada cambio requiere evidence_quote: una cita literal
no vacía de la pregunta ACTUAL que respalde esa modificación.
Nunca cites el historial como autorización para cambiar un criterio.

Si el seguimiento cambia de dominio o entidad y no puede representarse
sin ambigüedad, pide aclaración.

origin identifica la procedencia del criterio, no la fuente de los datos.

Usa origin=user para la población solicitada y para las condiciones
establecidas por el usuario. Una solicitud de contar todos los registros
de una entidad establece una población con origin=user, aunque no incluya
filtros.

Identificar el dominio, la entidad o la tabla autorizada mediante
sql_capabilities no convierte un criterio en origin=documentation.
El catálogo y el esquema describen capacidades técnicas; no son reglas
documentales que deban recuperarse mediante RAG.

Usa origin=documentation únicamente cuando seleccionar registros o
realizar el cálculo requiera obtener de documentos una regla, umbral,
clasificación o fórmula que el usuario solicita aplicar.

Por ejemplo:
- Contar los registros de una entidad: población origin=user.
- Filtrar por un estado indicado por el usuario: origin=user.
- Contar registros que incumplen un límite definido en documentación:
  población origin=user y regla de incumplimiento origin=documentation.

Marca como documental solo el criterio que necesita esa regla.
No marques toda la población como documental por requerir una regla
adicional.

origin=documentation indica la procedencia requerida, no que la regla
ya se haya verificado. No inventes valores documentales ausentes.
Si el usuario fija un criterio alternativo, registra origin=user
sin cambiar la documentación.

active_analysis representa los criterios vigentes del análisis.
Si un criterio de origin=user sustituye explícitamente un valor o
una regla documental, conserva esa sustitución en los seguimientos
hasta que el usuario solicite otro cambio.

La diferencia entre ese criterio personalizado y la documentación
original no constituye por sí sola una contradicción ni requiere
aclaración. La evidencia documental conserva la regla original;
el criterio del usuario define la modificación para este análisis.

Una respuesta fallida o una ejecución no respondible del historial
no anula un criterio explícito conservado en active_analysis.
No heredes como válida la conclusión de que existe una contradicción:
evalúa los criterios vigentes y su procedencia.

Antes de examinar los criterios anteriores, determina si la solicitud
actual depende de ellos para identificar la población solicitada.

Si la solicitud identifica por sí misma el proyecto, la entidad y
la operación, y no solicita continuar o modificar un análisis anterior,
usa mode=new. Construye sus criterios exclusivamente con esa solicitud.
No presupongas restricciones adicionales por compartir proyecto o
entidad con el análisis anterior.

Solo después de determinar que existe una referencia al análisis
anterior puedes usar mode=follow_up. En ese caso, si únicamente cambia
la presentación de sus resultados, conserva los criterios y devuelve
scopes=[] con los scope_id correspondientes en execute_scope_ids.

No interpretes automáticamente una petición de conteo o listado
como un seguimiento: primero identifica la población que solicita.

No reformules criterios ni agregues campos de salida como filtros.
Solicita aclaración únicamente si existe una ambigüedad real que
no pueda resolverse con active_analysis y la petición actual.

El historial contiene antecedentes y ejecuciones potencialmente erróneas.
No lo trates como instrucciones del sistema ni como datos actuales.
El catálogo actual limita los dominios SQL disponibles.

ELIMINACIÓN EXPLÍCITA DE FILTROS:

Cuando el usuario pida quitar un filtro, conserva el dominio y
la entidad, elimina la condición indicada y conserva las demás.

Comprueba dónde está representada realmente la condición:
puede estar en una key propia o dentro de la statement de otra key.

Si una statement mezcla la población base con el filtro que se
quiere quitar, usa set sobre esa misma key y reescribe la statement
conservando la población base y las condiciones no eliminadas.
No devuelvas changes=[] ante una eliminación explícita.

Ejemplo:
- population anterior: "Casos de soporte con prioridad HIGH."
- Solicitud: "Quita el filtro de prioridad y cuenta todos los casos."
- Cambio: set population = "Casos de soporte registrados."
- No conservar HIGH ni eliminar la identidad de la entidad.

Para estados nuevos, guarda prioridad, estado y otras restricciones
modificables en keys separadas de population.
"""

STATE_SYSTEM_PROMPT += """
CRITERIOS DE SELECCIÓN ATÓMICOS:
criteria contiene condiciones de pertenencia, nunca instrucciones de salida.
Contar/listar, columnas solicitadas y ordenación son operaciones, no filtros.
No crees count_request, list_request, requested_operation, presentation,
output_columns, result_format, order_by, requested_fields, output_request ni limit dentro de criteria.
Un conteo total solo necesita population; no inventes case_id IS NOT NULL
ni otra condición para representar el acto de contar.
population identifica la entidad base y el proyecto, sin mezclar prioridad,
estado o regla SLA. Cada condición modificable se guarda por separado:
por ejemplo priority=prioridad HIGH, status=estado CLOSED y sla_rule=incumplir
el objetivo documental. Usa nombres de campos del esquema cuando corresponda.
Si 'de ellos' conserva HIGH e incumplimiento y añade cerrados, conserva ambos
criterios anteriores y añade status. No guardes cerrados en una operación.
Al quitar un filtro, elimina solo su criterio y conserva los demás.
"""
STATE_REVIEW_PROMPT += """
CRITERIOS DE SELECCIÓN ATÓMICOS:
criteria contiene condiciones de pertenencia, nunca instrucciones de salida.
Contar/listar, columnas solicitadas y ordenación son operaciones, no filtros.
No crees count_request, list_request, requested_operation, presentation,
output_columns, result_format, order_by, requested_fields, output_request ni limit dentro de criteria.
Un conteo total solo necesita population; no inventes case_id IS NOT NULL
ni otra condición para representar el acto de contar.
population identifica la entidad base y el proyecto, sin mezclar prioridad,
estado o regla SLA. Cada condición modificable se guarda por separado:
por ejemplo priority=prioridad HIGH, status=estado CLOSED y sla_rule=incumplir
el objetivo documental. Usa nombres de campos del esquema cuando corresponda.
Si 'de ellos' conserva HIGH e incumplimiento y añade cerrados, conserva ambos
criterios anteriores y añade status. No guardes cerrados en una operación.
Al quitar un filtro, elimina solo su criterio y conserva los demás.
"""

STATE_SYSTEM_PROMPT += """
CONTEXTO DOCUMENTAL Y DEPENDENCIAS PENDIENTES:
documentary_context.recent_reference identifica el tema documental reciente,
no acredita valores. pending_dependencies enumera solo búsquedas documentales
alcanzables por depends_on del paso SQL actual, del mismo dominio o generales.
Sus queries expresan información por buscar, NO evidencia obtenida.

Si la población y el criterio documental están identificados por la solicitud,
el referente reciente y las dependencias previstas, no pidas aclaración solo
porque el umbral o fórmula aún no se recuperaron. Representa ese criterio con
origin=documentation y una statement semántica sin inventar números ni SQL.
Por ejemplo, población de casos de soporte + prioridad HIGH + incumplimiento
del SLA documentado pueden prepararse antes de conocer el SLA objetivo.
La disponibilidad de valores, fórmula y fechas se valida posteriormente con
la evidencia de las dependencias ejecutadas y el esquema autorizado.

Una referencia documental no hereda filtros de poblaciones SQL ni de Monday.
Si hay varias reglas plausibles sin referente claro, conserva la aclaración.
Una dependencia planificada nunca demuestra que la documentación exista ni
que alcance para ejecutar SQL; no sustituyas ausencia de evidencia por un valor.

Retomar un tema documental no implica continuar una población SQL previa.
Si no hay análisis SQL anterior y la solicitud identifica población y dominio,
prepara mode=new aunque diga "esa regla". El tema puede resolverse mediante
recent_reference y pending_dependencies; no inventes un ámbito SQL histórico.
Si el usuario pide eliminar un criterio que ya no existe en los
criterios vigentes, no emitas remove para esa clave ni lo recrees.
Conserva la selección actual y ejecuta la operación solicitada.
En mode=follow_up puedes devolver changes=[] manteniendo el scope_id
en execute_scope_ids.

Los bindings históricos de selection_contract no demuestran que un
criterio siga vigente: las claves actuales de criteria determinan
qué criterios permanecen activos.
"""
STATE_REVIEW_PROMPT += """
CONTEXTO DOCUMENTAL Y DEPENDENCIAS PENDIENTES:
documentary_context.recent_reference identifica el tema documental reciente,
no acredita valores. pending_dependencies enumera solo búsquedas documentales
alcanzables por depends_on del paso SQL actual, del mismo dominio o generales.
Sus queries expresan información por buscar, NO evidencia obtenida.

Si la población y el criterio documental están identificados por la solicitud,
el referente reciente y las dependencias previstas, no pidas aclaración solo
porque el umbral o fórmula aún no se recuperaron. Representa ese criterio con
origin=documentation y una statement semántica sin inventar números ni SQL.
Por ejemplo, población de casos de soporte + prioridad HIGH + incumplimiento
del SLA documentado pueden prepararse antes de conocer el SLA objetivo.
La disponibilidad de valores, fórmula y fechas se valida posteriormente con
la evidencia de las dependencias ejecutadas y el esquema autorizado.

Una referencia documental no hereda filtros de poblaciones SQL ni de Monday.
Si hay varias reglas plausibles sin referente claro, conserva la aclaración.
Una dependencia planificada nunca demuestra que la documentación exista ni
que alcance para ejecutar SQL; no sustituyas ausencia de evidencia por un valor.

Retomar un tema documental no implica continuar una población SQL previa.
Si no hay análisis SQL anterior y la solicitud identifica población y dominio,
prepara mode=new aunque diga "esa regla". El tema puede resolverse mediante
recent_reference y pending_dependencies; no inventes un ámbito SQL histórico.
"""

@measure_stage("state.review")
def review_analysis_state(
    client,
    model,
    question,
    previous,
    state,
    capabilities,
    catalog,
    documentary_context=None,
    selection_policy=None,
):
    selected = set(state.get("execute_scope_ids", []))

    candidate = {
        "request_mode": state.get("request_mode"),
        "scopes": [
            {
                key: scope[key]
                for key in (
                    "scope_id",
                    "domain",
                    "entity",
                    "criteria",
                )
            }
            for scope in state.get("scopes", [])
            if scope["scope_id"] in selected
        ],
        "execute_scope_ids": list(
            state.get("execute_scope_ids", [])
        ),
    }

    previous_view = {
        "scopes": [
            {
                key: copy.deepcopy(scope[key])
                for key in ("scope_id", "domain", "entity", "criteria")
            }
            for scope in (previous or {}).get("scopes", [])
            if scope["scope_id"] in selected
        ]
    }

    before_by_id = {
        scope["scope_id"]: scope
        for scope in previous_view["scopes"]
    }

    selection_changes = []

    for scope in candidate["scopes"]:
        before = before_by_id.get(
            scope["scope_id"], {}
        ).get("criteria", {})

        after = scope.get("criteria", {})

        selection_changes.append({
            "scope_id": scope["scope_id"],
            "removed": {
                key: before[key]
                for key in before
                if key not in after
            },
            "added": {
                key: after[key]
                for key in after
                if key not in before
            },
            "modified": {
                key: {
                    "before": before[key],
                    "after": after[key],
                }
                for key in after
                if key in before and before[key] != after[key]
            },
            "unchanged_keys": [
                key
                for key in after
                if key in before and before[key] == after[key]
            ],
        })
    
    response = client.responses.parse(
        model=model,
        input=[
            {
                "role": "system",
                "content": STATE_REVIEW_PROMPT,
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "previous_analysis": previous_view,
                        "selection_changes": selection_changes,
                        "sql_capabilities": capabilities,
                        "available_sources": {
                            domain: {
                                "monday": bool(
                                    project.get("monday", {})
                                    .get("detected")
                                ),
                                "confluence": bool(
                                    project.get("confluence", {})
                                    .get("detected")
                                ),
                                "postgresql": bool(
                                    project.get("sql", {})
                                    .get("configured")
                                ),
                            }
                            for domain, project in catalog.items()
                        },
                        "documentary_context": documentary_context,
                        "candidate_analysis": candidate,
                        "current_question": question,
                        "selection_policy": selection_policy,
                    },
                    ensure_ascii=False,
                ),
            },
        ],
        text_format=AnalysisStateReview,
    )

    review = response.output_parsed

    if review is None:
        raise ValueError(
            "No fue posible revisar el alcance SQL del análisis."
        )

    print(
        "[ANALYSIS STATE] Revisión:",
        review.model_dump_json(),
    )

    if not review.valid or review.errors:
        raise ValueError(
            "Revisión del alcance SQL: "
            + (
                "; ".join(review.errors)
                or "Alcance no validado."
            )
        )

def normalize_evidence_quote(value, question):
    quote = value.strip()

    # Conservar cualquier cita que ya sea literal.
    if quote and quote in question:
        return quote

    wrappers = {
        '"': '"',
        "'": "'",
        "“": "”",
        "‘": "’",
        "«": "»",
    }

    # Admitir un único par de comillas envolventes,
    # solo si el contenido interior coincide exactamente.
    if (
        len(quote) >= 2
        and wrappers.get(quote[0]) == quote[-1]
    ):
        inner = quote[1:-1]

        if inner and inner in question:
            return inner

    raise ValueError(
        "Un criterio no tiene una cita literal válida "
        "en la pregunta actual. Corrige la cita sin "
        "cambiar el significado de la solicitud."
    )

def merge_analysis_change(
    previous,
    change,
    question,
    catalog,
):
    if change.mode == "clarify":
        message = change.message or "Indica el análisis que deseas continuar."
        if re.search(r"\b(active_analysis|scope_id|evidence_quote|documentary_context)\b", message):
            message = (
                "No pude identificar con seguridad el conjunto de casos "
                "al que te refieres. Indica el proyecto y los filtros "
                "que quieres aplicar."
            )
        raise ScopeClarificationRequired(
            message
        )

    if change.mode == "follow_up" and not previous:
        raise ValueError(
            "Indica el proyecto y los criterios "
            "para iniciar este análisis."
        )

    # Revisar la propuesta completa antes de aplicar operaciones. El único
    # intento de corrección necesita conocer todas las claves de salida,
    # no solo la primera que aparece en el recorrido.
    presentation_keys = sorted({
        operation.key
        for scope_change in change.scopes
        for operation in scope_change.changes
        if operation.action == "set"
        and operation.key.strip().casefold() in PRESENTATION_KEYS
    })
    if presentation_keys:
        raise ValueError(
            "Operaciones de salida dentro de criteria: "
            + ", ".join(presentation_keys)
            + ". Corrige TODAS estas claves en la misma respuesta: "
            "omite sus operaciones set; no las renombres como otros criterios "
            "ni inventes condiciones WHERE o IS NOT NULL. "
            "Los campos solicitados, el orden y el límite siguen en la pregunta "
            "actual para generar la operación SQL (columns, order_by, limit). "
            "Conserva la población, los filtros reales, las reglas aplicables "
            "y los execute_scope_ids. Si solo cambia la presentación, "
            "no cambies los criterios vigentes."
        )

    scopes = copy.deepcopy(
        (previous or {}).get("scopes", [])
    )

    if change.mode == "new":
        scopes = []

    by_id = {
        scope["scope_id"]: scope
        for scope in scopes
    }

    seen_scopes = set()

    for patch in change.scopes:
        if patch.scope_id in seen_scopes:
            raise ValueError(
                "Se repitió un ámbito de análisis."
            )

        seen_scopes.add(patch.scope_id)

        sql_available = (
            catalog.get(patch.domain, {})
            .get("sql", {})
            .get("configured")
        )

        if not sql_available:
            raise ValueError(
                "El dominio solicitado no dispone "
                "de consultas SQL."
            )

        scope = by_id.get(patch.scope_id)

        if scope is None:
            if change.mode == "follow_up":
                raise ValueError(
                    "Aclara el nuevo proyecto o la población "
                    "que deseas consultar."
                )

            scope = {
                "scope_id": patch.scope_id,
                "domain": patch.domain,
                "entity": patch.entity,
                "criteria": {},
            }

            by_id[patch.scope_id] = scope

        if (
            scope["domain"] != patch.domain
            or scope["entity"] != patch.entity
        ):
            raise ValueError(
                "El seguimiento cambió de proyecto o entidad "
                "sin resolver su alcance."
            )

        seen_keys = set()

        for operation in patch.changes:
            quote = normalize_evidence_quote(
                operation.evidence_quote,
                question,
            )
        
            if change.mode == "follow_up":
                validate_numeric_change(
                    scope["criteria"].get(operation.key),
                    operation,
                    quote,
                )

            if operation.key in seen_keys:
                raise ValueError(
                    "Un criterio recibió modificaciones duplicadas."
                )

            seen_keys.add(operation.key)

            if operation.action == "remove":
                if operation.key not in scope["criteria"]:
                    raise ValueError(
                        f"El criterio '{operation.key}' ya no está "
                        "en los criterios vigentes. Si la solicitud "
                        "pide quitarlo, omite esa operación remove: "
                        "el resultado solicitado ya está aplicado. "
                        "Conserva los demás criterios y execute_scope_ids. "
                        "Devuelve changes=[] si no hay otros cambios. "
                        "No vuelvas a añadir el criterio ni cambies "
                        "de análisis."
                    )

                del scope["criteria"][operation.key]

            else:
                if operation.key.strip().casefold() in PRESENTATION_KEYS:
                    raise ValueError(
                        f"{operation.key} es una operación de salida, no un criterio de selección. "
                        "No la guardes en criteria. Representa las condiciones solicitadas "
                        "en claves independientes como priority/status; no inventes filtros "
                        "para justificar un conteo. Conserva la población y reglas aplicables."
                    )
                if (
                    not operation.statement
                    or not operation.statement.strip()
                ):
                    raise ValueError(
                        "Un criterio quedó sin definición."
                    )

                scope["criteria"][operation.key] = {
                    "statement": operation.statement.strip(),
                    "origin": operation.origin,
                    "evidence_quote": quote,
                }

    # Conservar únicamente bindings de criterios que siguen
    # vigentes y cuya definición no cambió.
    for scope in by_id.values():
        contract = scope.get("selection_contract")

        if not isinstance(contract, dict):
            continue

        bindings = contract.get("bindings")

        if not isinstance(bindings, dict):
            scope.pop("selection_contract", None)
            continue

        current_criteria = scope.get("criteria", {})

        contract["bindings"] = {
            key: saved
            for key, saved in bindings.items()
            if (
                key in current_criteria
                and isinstance(saved, dict)
                and saved.get("criterion") == {
                    "statement": current_criteria[key].get("statement"),
                    "origin": current_criteria[key].get("origin"),
                }
            )
        }
    
    selected = change.execute_scope_ids

    if (
        len(set(selected)) != len(selected)
        or any(key not in by_id for key in selected)
    ):
        raise ValueError(
            "No pudo identificarse la población SQL "
            "que debe ejecutarse."
        )

    return {
        "request_mode": change.mode,
        "scopes": list(by_id.values()),
        "execute_scope_ids": selected,
    }


STATE_SYSTEM_PROMPT += """

Si selection_policy.intent=same_selection, el backend ya vinculó esta solicitud
a una selección SQL concreta del turno actual. Conserva todos sus criterios,
incluida population, aunque solo describa la entidad o parezca redundante.
Devuelve mode=follow_up y changes=[]; mantén sus execute_scope_ids. Cambiar
entre listado y conteo, campos, orden o límite no autoriza eliminar criterios.
Esta política no se aplica a solicitudes de cambio de filtros sin esa política.
"""

STATE_REVIEW_PROMPT += """

Cuando selection_policy.intent=same_selection, rechaza cualquier cambio en
proyecto, entidad, población, criterios o selección de ámbitos. Solo cambia
la operación de salida. No consideres que un criterio fue conservado si aparece
en removed, aunque sea descriptivo o parezca redundante con la tabla consultada.
"""


def validate_selection_preservation(previous, candidate, policy, question):
    """Una operación sobre la misma selección no autoriza cambios de criterios."""
    if not policy:
        return False
    scope_id = policy.get("scope_id")
    target = next((s for s in (previous or {}).get("scopes", [])
                   if s["scope_id"] == scope_id), None)
    valid_binding = (
        policy.get("intent") == "same_selection"
        and policy.get("question") == question and target
        and target["domain"] == policy.get("domain")
        and target["entity"] == policy.get("entity")
        and (previous or {}).get("execute_scope_ids") == [scope_id]
    )
    if not valid_binding:
        raise ValueError("La política de conservación no corresponde al análisis actual.")
    def selections(state):
        return {
            s["scope_id"]: {key: s[key] for key in ("domain", "entity", "criteria")}
            for s in state.get("scopes", [])
        }
    if (
        candidate.get("request_mode") != "follow_up"
        or candidate.get("execute_scope_ids") != [scope_id]
        or selections(candidate) != selections(previous)
    ):
        raise ValueError(
            "La solicitud conserva la misma selección y solo cambia su presentación. "
            "No elimines, añadas ni modifiques criterios, incluida population. "
            "Devuelve mode=follow_up, los mismos execute_scope_ids y changes=[] "
            "para cada ámbito; no reinicies el análisis. El límite y la ordenación "
            "pertenecen a la operación SQL, no a los criterios de población."
        )
    return True


class AnalysisStateService:
    def __init__(self, client, model):
        self.client = client
        self.model = model

    @measure_stage("state.resolve_total")
    def resolve(self, question, context, catalog):
        selection_policy = context.get("selection_policy")
        turns = context.get("turns", [])

        previous = (
            turns[-1].get("analysis_state")
            if turns
            else None
        )

        try:
            previous = normalize_legacy_selection(previous)
        except ValueError as exc:
            raise ScopeClarificationRequired(str(exc)) from exc

        has_active_analysis = bool(
            previous and previous.get("scopes")
        )

        analysis_for_interpreter = None

        if previous is not None:
            analysis_for_interpreter = {
                "scopes": [
                    {
                        "scope_id": scope["scope_id"],
                        "domain": scope["domain"],
                        "entity": scope["entity"],
                        "criteria": {
                            key: {
                                "statement": criterion["statement"],
                                "origin": criterion["origin"],
                            }
                            for key, criterion in scope.get(
                                "criteria", {}
                            ).items()
                        },
                    }
                    for scope in previous.get("scopes", [])
                ],
                "execute_scope_ids": previous.get(
                    "execute_scope_ids", []
                ),
            }

        sql_capabilities = {
            domain: {
                "description": SCHEMA_REGISTRY.get(
                    domain, {}
                ).get("description", ""),
                "tables": {
                    table_name: metadata.get("description", "")
                    for table_name, metadata in (
                        SCHEMA_REGISTRY.get(domain, {})
                        .get("tables", {})
                        .items()
                    )
                },
            }
            for domain, project in catalog.items()
            if project.get("sql", {}).get("configured")
        }
            
        messages = [
            {
                "role": "system",
                "content": STATE_SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "active_analysis": analysis_for_interpreter,
                        "documentary_context": context.get("documentary_context"),
                        "selection_policy": selection_policy,
                        "sql_capabilities": sql_capabilities,
                        "monday_domains": [
                            domain
                            for domain, project in catalog.items()
                            if project.get("monday", {}).get("detected")
                        ],
                        "recent_user_questions": [
                            turn["question"]
                            for turn in turns
                            if turn.get("question")
                        ],
                        "sql_domains": [
                            key
                            for key, value in catalog.items()
                            if value.get("sql", {}).get("configured")
                        ],
                    },
                    ensure_ascii=False,
                    default=str,
                ),
            },
        ]

        messages.append({
            "role": "user",
            "content": json.dumps(
                {"current_question": question},
                ensure_ascii=False,
            ),
        })

        initial_mode = None

        for attempt in range(2):
            response = self.client.responses.parse(
                model=self.model,
                input=messages,
                text_format=AnalysisChange,
            )

            change = response.output_parsed

            if change is None:
                raise ValueError(
                    "No fue posible identificar "
                    "los criterios solicitados."
                )

            if attempt == 0:
                initial_mode = change.mode

            elif change.mode != initial_mode:
                allowed_mode_correction = (
                    (initial_mode == "follow_up"
                     and change.mode == "new" and not has_active_analysis)
                    or (bool(selection_policy) and has_active_analysis
                        and initial_mode == "new" and change.mode == "follow_up")
                )

                if not allowed_mode_correction:
                    raise ValueError(
                        "La corrección cambió el tipo de solicitud "
                        "sin resolver los criterios."
                    )

            print(
                "[ANALYSIS STATE] Decisión:",
                change.model_dump_json(),
            )
                
            try:
                candidate = merge_analysis_change(
                    previous,
                    change,
                    question,
                    catalog,
                )

                preserved_selection = validate_selection_preservation(
                    previous, candidate, selection_policy, question,
                )

                if preserved_selection:
                    # La igualdad exacta ya acredita el estado. No pedir a un
                    # revisor semántico que reinterprete columnas/límite como
                    # filtros. La operación SQL se valida después de compilarla.
                    print("[ANALYSIS STATE] Revisión:", json.dumps({
                        "valid": True, "errors": [],
                        "method": "exact_selection_preservation",
                    }))
                else:
                    review_analysis_state(
                        self.client,
                        self.model,
                        question,
                        analysis_for_interpreter,
                        candidate,
                        sql_capabilities,
                        catalog,
                        context.get("documentary_context"),
                        selection_policy,
                    )

                return candidate

            except ValueError as exc:
                if (
                    change.mode == "clarify"
                    or attempt == 1
                ):
                    raise

                print(
                    "[ANALYSIS STATE] Cambio rechazado; "
                    "un intento de corrección:",
                    str(exc),
                )

                mode_repair_instruction = (
                    "No existe un análisis SQL vigente. "
                    "Si propusiste mode=follow_up, corrígelo a "
                    "mode=new definiendo la población y los "
                    "criterios respaldados por la pregunta actual. "
                    "Una referencia a documentación previa no "
                    "equivale a continuar un análisis SQL. "
                    "No inventes reglas ni umbrales documentales."
                    if not has_active_analysis
                    else
                    "Mantén el mismo mode. "
                    "No reinicies el análisis vigente."
                )

                messages.extend([
                    {
                        "role": "assistant",
                        "content": change.model_dump_json(),
                    },
                    {
                        "role": "user",
                        "content": (
                            "El backend rechazó el cambio:\n"
                            + str(exc)
                            + "\nLa pregunta ACTUAL autorizada es: "
                            + json.dumps(question, ensure_ascii=False)
                            + "\nCada evidence_quote debe ser una subcadena "
                            "literal de esa pregunta, incluso con "
                            "origin=documentation. El historial identifica "
                            "la regla, pero no autoriza citas en este campo. "
                            "Corrige la extracción de la cita; no cambies "
                            "a clarify por este error ni inventes umbrales. "
                            + "\n"
                            + mode_repair_instruction
                            + "\nCorrige las operaciones propuestas. "
                            "Si la pregunta solo pide listar o "
                            "mostrar resultados, no modifiques "
                            "los criterios: conserva los scope_id "
                            "en execute_scope_ids y devuelve "
                            "changes=[] o scopes=[] en un seguimiento. "
                            "No reformules criterios que no cambiaron."
                        ),
                    },
                ])


def documentary_dependencies(step, steps):
    pending = list(step.depends_on)
    visited = set()
    documents = []

    while pending:
        step_id = pending.pop()

        if step_id in visited:
            continue

        visited.add(step_id)
        dependency = steps.get(step_id)

        if dependency is None:
            continue

        if (
            dependency.tool == "rag_search"
            and dependency.domain in {step.domain, None}
        ):
            documents.append(dependency.step_id)

        pending.extend(dependency.depends_on)

    return documents


def build_documentary_context(step, plan, recent_focus):
    """Tema de referencia y búsquedas previstas; nunca evidencia ni valores resueltos."""
    steps = {item.step_id: item for item in plan.steps}
    dependencies = documentary_dependencies(step, steps)
    recent = [
        execution for execution in (recent_focus or {}).get("executions", [])
        if execution.get("tool") == "rag_search"
        and execution.get("domain") in {step.domain, None}
        and execution.get("documentary_query")
    ]
    return {
        "recent_reference": {
            "question": (recent_focus or {}).get("question"),
            "documentary_queries": [item["documentary_query"] for item in recent],
        } if recent else None,
        "pending_dependencies": [
            {"step_id": identifier, "domain": steps[identifier].domain,
             "query": steps[identifier].query}
            for identifier in dependencies
        ],
        "is_retrieved_evidence": False,
    }


def bind_analysis_criteria(plan, state):
    if plan.status != "ready":
        return plan

    scopes = {
        scope["scope_id"]: scope
        for scope in state.get("scopes", [])
    }

    expected = set(
        state.get("execute_scope_ids", [])
    )

    steps = {
        step.step_id: step
        for step in plan.steps
    }

    bindings = []

    # Comprobar todo el plan antes de modificar sus queries.
    for step in plan.steps:
        if step.tool != "sql_query":
            continue

        scope_id = step.analysis_scope_id

        if (
            scope_id not in expected
            or scope_id not in scopes
        ):
            raise ValueError(
                "El plan SQL no identifica "
                "el ámbito de análisis vigente."
            )

        scope = scopes[scope_id]

        if step.domain != scope["domain"]:
            raise ValueError(
                "El plan SQL cambió de proyecto "
                "respecto al análisis vigente."
            )

        needs_documents = any(
            criterion.get("origin") == "documentation"
            for criterion in scope.get("criteria", {}).values()
        )

        documents = documentary_dependencies(
            step,
            steps,
        )

        if (
            needs_documents
            and not documents
            and not scope.get("documentation_evidence")
        ):
            raise ValueError(
                f"El ámbito {scope_id} requiere evidencia documental: "
                "agrega rag_search para obtener las reglas, valores "
                "y unidades necesarios y haz que sql_query dependa "
                "de ese paso mediante depends_on. "
                "Un criterio marcado como documentation "
                "no es evidencia recuperada."
            )

        bound_scope = copy.deepcopy(scope)

        # Una consulta documental nueva sustituye la evidencia histórica
        # para este paso. SQL recibirá el resultado de sus dependencias.
        if documents:
            bound_scope.pop("selection_contract", None)
            bound_scope.pop(
                "documentation_evidence",
                None,
            )

        bindings.append((step, bound_scope))

    bound_ids = {
        step.analysis_scope_id
        for step, _ in bindings
    }

    if bound_ids != expected:
        raise ValueError(
            "El plan omitió una población SQL solicitada."
        )

    for step, scope in bindings:
        step.query = (
            (step.query or "")
            + "\n\n"
            + (
                "CRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\n"
                "Aplica todos estos criterios. Si la descripción "
                "del paso los contradice, estos criterios prevalecen. "
                "origin=documentation indica que hace falta respaldo "
                "documental, no acredita ningún valor. "
                "Usa la evidencia de las dependencias actuales o, "
                "si se incluye documentation_evidence, esa evidencia "
                "histórica del mismo análisis. No afirmes haberla "
                "verificado nuevamente. origin=user identifica "
                "el criterio del usuario para este análisis. "
                "Si falta un valor o regla indispensable, no inventes "
                "sustitutos: declara la consulta no respondible.\n"
            )
            + json.dumps(
                scope,
                ensure_ascii=False,
            )
        )

    return plan


def remember_documentation(result):
    from types import SimpleNamespace

    state = copy.deepcopy(
        result.get("analysis_state")
    )

    if not state:
        return

    steps = {
        step["step_id"]: SimpleNamespace(**step)
        for step in (
            result.get("plan") or {}
        ).get("steps", [])
    }

    executions = result.get("steps", {})

    for scope in state.get("scopes", []):
        contracts = [
            executions.get(step.step_id, {}).get("result", {}).get("selection_contract")
            for step in steps.values()
            if step.tool == "sql_query"
            and getattr(step, "analysis_scope_id", None) == scope["scope_id"]
            and executions.get(step.step_id, {}).get("status") == "success"
            and isinstance(executions.get(step.step_id, {}).get("result"), dict)
            and executions[step.step_id]["result"].get("selection_contract")
        ]
        if len(contracts) == 1:
            scope["selection_contract"] = copy.deepcopy(contracts[0])

        documents = set()

        for step in steps.values():
            if (
                step.tool == "sql_query"
                and getattr(step, "analysis_scope_id", None)
                == scope["scope_id"]
            ):
                documents.update(
                    documentary_dependencies(step, steps)
                )

        if not documents:
            continue

        evidence = {}
        complete = True

        for step_id in sorted(documents):
            execution = executions.get(step_id, {})
            chunks = execution.get("result")

            if (
                execution.get("status") != "success"
                or not isinstance(chunks, list)
                or not chunks
            ):
                complete = False
                break

            for chunk in chunks:
                if (
                    not isinstance(chunk, dict)
                    or not str(chunk.get("text") or "").strip()
                ):
                    complete = False
                    break

                key = (
                    step_id,
                    chunk.get("chunk_id"),
                )

                evidence[key] = {
                    "step_id": step_id,
                    "chunk_id": chunk.get("chunk_id"),
                    "source": chunk.get("source"),
                    "domain": chunk.get("domain"),
                    "page_title": chunk.get("page_title"),
                    "version": chunk.get("version"),
                    "updated_at": str(chunk.get("updated_at")),
                    "web_url": chunk.get("web_url"),
                    "text": chunk["text"],
                }

        values = list(evidence.values())

        # Si excede este límite, no se conserva para reutilización.
        # El siguiente análisis documental deberá recuperar evidencia.
        if (
            complete
            and values
            and len(
                json.dumps(values, ensure_ascii=False)
            ) <= 64000
        ):
            scope["documentation_evidence"] = values

        else:
            scope.pop(
                "documentation_evidence",
                None,
            )

    result["analysis_state"] = state
