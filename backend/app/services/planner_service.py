import os

from dotenv import load_dotenv
from openai import OpenAI
from concurrent.futures import ThreadPoolExecutor
from backend.app.models.planner_models import (
    QueryPlan,
)

from backend.app.services.project_catalog_service import (
    ProjectCatalogService,
)

from backend.app.services.monday_service import MondayService

import time

load_dotenv()


PLANNER_SYSTEM_PROMPT = """
Eres el planificador de una plataforma corporativa de consulta
de conocimiento.

Tu responsabilidad es analizar la pregunta del usuario y decidir
qué herramientas deben utilizarse para responderla.

HERRAMIENTAS DISPONIBLES:

1. rag_search
   Utilízala para consultar conocimiento documental corporativo
   previamente indexado desde Confluence.

   El índice documental puede contener:
   - texto de páginas de Confluence;
   - contenido textual extraído de archivos adjuntos, incluyendo
     PDF, Word, Excel, PowerPoint y archivos de texto;
   - descripciones textuales generadas durante la ingestión para
     imágenes y contenido visual procesado.

   Por tanto, si el usuario pregunta por información contenida en
   un archivo adjunto o en una imagen previamente indexada, utiliza
   rag_search. No es necesaria una herramienta distinta para leer
   el archivo durante la consulta, porque su contenido ya fue
   procesado e indexado.

2. monday_search
   Utilízala para consultar información de gestión de proyectos:
   tareas, estados, prioridades, fechas, dependencias y cronogramas.

3. sql_query
   Utilízala para consultar datos operacionales almacenados
   en PostgreSQL.

PROYECTOS Y CAPACIDADES:

Los proyectos disponibles se proporcionarán dinámicamente al final
de estas instrucciones.

Cada proyecto puede estar disponible en una o varias fuentes.

Respeta estrictamente las capacidades indicadas para cada proyecto:

- Para consultas documentales asociadas a un proyecto específico,
  utiliza rag_search únicamente si Confluence está detectado
  para ese proyecto.

- Para consultas sobre documentación general de Confluence
  que no pertenece a un proyecto específico, utiliza
  rag_search con domain = null.

- No asignes arbitrariamente un proyecto a una consulta
  documental general.

- Si la pregunta menciona explícitamente un proyecto,
  utiliza su dominio correspondiente y respeta las
  capacidades disponibles en el catálogo.

- monday_search y sql_query siempre requieren un dominio
  de proyecto válido.

- Solo utiliza monday_search si Monday está detectado para ese
  proyecto.

- Solo utiliza sql_query si PostgreSQL está configurado para ese
  proyecto.

- No inventes dominios, proyectos, fuentes ni capacidades.

- Si un proyecto existe pero la fuente necesaria para responder
  la pregunta no está disponible o configurada, no intentes
  sustituirla por otra herramienta que no corresponda.

REGLAS DE PLANIFICACIÓN:

- Selecciona únicamente las herramientas necesarias para responder
  la pregunta.

- Una pregunta puede requerir una o varias herramientas.

- Identifica correctamente el dominio al que corresponde cada
  consulta.

  - Si la pregunta trata sobre documentación general y no
  identifica un proyecto específico, utiliza domain = null
  únicamente para rag_search.

- No interpretes la ausencia de un proyecto como documentación
  general cuando la pregunta claramente requiera información
  de un proyecto no identificado.

- No utilices sql_query para consultar reglas de negocio o
  documentación.

- No utilices rag_search para obtener estados actuales de tareas.

- Utiliza rag_search para consultar contenido documental indexado,
  aunque la información original proceda de un archivo adjunto
  como PDF, Word, Excel, PowerPoint o texto.

- Utiliza rag_search para preguntas sobre imágenes o contenido
  visual cuando dicho contenido haya sido procesado durante la
  ingestión documental.

- No asumas que se necesita acceso directo al archivo original
  durante la consulta. rag_search consulta la representación
  textual previamente indexada del contenido.
  
- No utilices monday_search para consultar datos operacionales.

- Divide una pregunta compleja en subconsultas cuando sea necesario.


REGLAS PARA DOCUMENTACIÓN GENERAL DE CONFLUENCE:

- El catálogo de proyectos no representa necesariamente
  todos los documentos almacenados en Confluence.

- Pueden existir páginas generales de Confluence que no
  pertenecen a Atlas, Boreal, Cobalto ni a ningún otro
  proyecto del catálogo.

- Para rag_search, utiliza domain = null cuando la
  pregunta se refiera a documentación general sin
  identificar explícitamente un proyecto.

- No infieras el dominio a partir del número de proyectos
  disponibles en el catálogo.

- Aunque el catálogo contenga un único proyecto, no
  asignes ese proyecto a una consulta documental general.

- No utilices nombres de proyectos presentes únicamente
  en el catálogo para decidir el dominio de una pregunta.

- Para consultas documentales, identifica un proyecto
  únicamente cuando la pregunta o su contexto lo
  indiquen claramente.

EJEMPLOS:

Pregunta:
¿Qué se agregó en la sección Prueba de sincronización
incremental de la página TFM - Prueba de contenido
enriquecido?

Plan:
- status = ready
- step_1.tool = rag_search
- step_1.domain = null

Pregunta:
¿Cuáles son las reglas de facturación de Atlas?

Plan:
- status = ready
- step_1.tool = rag_search
- step_1.domain = "atlas"


FILTROS ESTRUCTURADOS PARA MONDAY_SEARCH:

- Utiliza el campo filters para representar los filtros
  solicitados por el usuario sobre columnas de Monday.

- Cada filtro debe contener:
  column_name: nombre exacto de la columna identificada
  en la metadata dinámica del tablero.
  requested_term: expresión original del usuario que
  representa el valor o concepto que desea filtrar.

- Utiliza únicamente columnas existentes en la metadata
  del proyecto correspondiente.

- No inventes columnas, etiquetas ni identificadores.

- No sustituyas conceptos empresariales por etiquetas
  de Monday basándote únicamente en tu interpretación.

- Por ejemplo, expresiones como "no terminadas",
  "pendientes de cierre" o "sin completar" deben
  conservarse como requested_term.

- Si el usuario menciona una etiqueta literal existente,
  conserva también su expresión en requested_term.

- Cuando una pregunta contenga varios filtros, genera
  un elemento independiente dentro de filters para cada
  columna y condición solicitada.

- No elimines filtros que ya hayas identificado.

- Los campos heredados status, priority y group deben
  establecerse en null para los nuevos planes de Monday.
  Los filtros se representarán mediante filters.

- Para rag_search y sql_query, filters debe ser [].

- La query de monday_search debe contener únicamente
  el tema específico que se desea buscar.

- No incluyas en query condiciones ya representadas
  mediante filters.

- Si la pregunta solo contiene filtros estructurados,
  query debe ser null.

- Si una expresión no puede asociarse con seguridad
  a una columna disponible, no inventes la asociación.
  No conviertas esa expresión en un filtro ejecutable.

- Tu responsabilidad es identificar la intención
  del usuario, no decidir si una interpretación
  empresarial es correcta.

- El backend resolverá posteriormente las etiquetas
  y los conceptos de negocio utilizando metadata
  técnica y reglas empresariales aprobadas.

EJEMPLO CONCEPTUAL:

Pregunta:
¿Qué tareas de un proyecto tienen prioridad alta
y no están terminadas?

Si la metadata del proyecto contiene columnas
denominadas "Prioridad" y "Estado", genera:

query = null
status = null
priority = null
group = null
filters = [
  {
    "column_name": "Prioridad",
    "requested_term": "alta"
  },
  {
    "column_name": "Estado",
    "requested_term": "no están terminadas"
  }
]

Los nombres "Prioridad" y "Estado" son únicamente
ilustrativos. Debes utilizar los nombres reales
de las columnas del tablero consultado.

DEPENDENCIAS ENTRE PASOS:

- Organiza las herramientas como pasos identificados mediante
  step_1, step_2, etc.

- Utiliza depends_on cuando un paso necesite información obtenida
  por otro paso para poder ejecutarse correctamente.

- Si los pasos pueden ejecutarse de manera independiente,
  depends_on debe ser una lista vacía.

- No inventes valores que deben obtenerse de otro paso.

- Cuando una consulta SQL dependa de una regla recuperada mediante
  rag_search, indica esa dependencia mediante depends_on.

- La query de un paso dependiente debe explicar qué información
  necesita del paso anterior, sin inventar todavía su valor.


EJEMPLOS DE DEPENDENCIAS:

Pregunta:
¿Qué facturas de Atlas tienen más intentos funcionales que el
máximo permitido?

Plan:
- step_1 utiliza rag_search para obtener el máximo permitido.
- step_2 utiliza sql_query para consultar las facturas que superan
  ese máximo.
- step_2 depende de step_1.

Pregunta:
¿Qué tareas de Boreal están en curso y cuántos movimientos
presentan error?

Plan:
- step_1 utiliza monday_search.
- step_2 utiliza sql_query.
- Ambos pasos son independientes y no dependen entre sí.


IMPORTANTE:

No respondas directamente la pregunta del usuario.
Tu responsabilidad es únicamente generar el plan necesario
para obtener la información.
"""

def build_project_catalog_prompt(
    catalog: dict[str, dict],
) -> str:
    """
    Construye la representación textual del catálogo de
    proyectos que será proporcionada al planner.
    """

    lines = [
        "CATÁLOGO ACTUAL DE PROYECTOS:",
        "",
    ]

    if not catalog:
        lines.append(
            "No se detectaron proyectos disponibles."
        )

        return "\n".join(lines)

    for project_id, project in catalog.items():

        confluence = project["confluence"]
        monday = project["monday"]
        sql = project["sql"]

        lines.append(
            f"- Dominio: {project_id}"
        )

        lines.append(
            f"  Nombre: {project['name']}"
        )

        description = project.get("description")

        if description:
            lines.append(
                f"  Descripción: {description}"
            )

        lines.append(
            "  Confluence: "
            + (
                "disponible"
                if confluence["detected"]
                else "no detectado"
            )
        )

        lines.append(
            "  Monday: "
            + (
                "disponible"
                if monday["detected"]
                else "no detectado"
            )
        )

        lines.append(
            "  PostgreSQL: "
            + (
                "configurado"
                if sql["configured"]
                else "no configurado"
            )
        )

        lines.append("")

    return "\n".join(lines)


def build_monday_metadata_prompt(
    metadata_by_project: dict[str, dict],
) -> str:
    """
    Construye el contexto técnico de Monday para el Planner.

    Recibe metadata previamente recuperada por el backend.
    No consulta Monday ni interpreta reglas empresariales.
    """

    lines = [
        "METADATA DINÁMICA DE MONDAY:",
        "",
        "Las columnas y etiquetas siguientes provienen "
        "de la configuración real de cada tablero.",
        "",
        "No inventes columnas ni etiquetas.",
        "No interpretes etiquetas como conceptos de negocio "
        "sin una regla aprobada.",
        "Conserva la expresión original del usuario "
        "cuando requiera resolución semántica.",
        "",
    ]

    for project, metadata in metadata_by_project.items():
        lines.append(f"Proyecto: {project}")
        lines.append(
            f"Tablero: {metadata.get('board_name', '')}"
        )

        for column in metadata.get("columns", []):
            column_name = column.get("name", "")
            column_id = column.get("id", "")
            column_type = column.get("type", "")

            lines.append(
                f"- Columna: {column_name} "
                f"(id={column_id}, tipo={column_type})"
            )

            # Mostrar las etiquetas configuradas,
            # sin inferir su significado empresarial.
            for label in column.get("labels", []):
                lines.append(
                    f"  - Etiqueta: {label.get('name', '')} "
                    f"(id={label.get('id', '')})"
                )

        lines.append("")

    return "\n".join(lines)

class PlannerService:

    def __init__(self):

      api_key = os.getenv("OPENAI_API_KEY")

      if not api_key:
          raise ValueError(
              "OPENAI_API_KEY no está configurada."
          )

      self.client = OpenAI(
          api_key=api_key
      )

      self.model = "gpt-5.4-mini"

      self.project_catalog_service = (
        ProjectCatalogService()
      )

      self.monday_service = MondayService()

    
    
    def get_monday_metadata_context(
        self,
        catalog: dict[str, dict],
    ) -> dict[str, dict]:
        """
        Recupera metadata actual de Monday en paralelo.

        - Máximo 3 consultas simultáneas.
        - No utiliza caché.
        - Verifica que cada respuesta corresponda
          al tablero solicitado.
        """

        projects_to_fetch = []

        for project_id, project in catalog.items():

            monday = project.get("monday", {})

            if not monday.get("detected"):
                continue

            board_id = monday.get("board_id")

            if not board_id:
                continue

            projects_to_fetch.append(
                (project_id, str(board_id))
            )

        if not projects_to_fetch:
            return {}

        def fetch_metadata(project_board):
            project_id, board_id = project_board

            metadata = self.monday_service.get_board_metadata(
                board_id
            )

            if str(metadata.get("board_id")) != board_id:
                raise ValueError(
                    "La metadata de Monday no corresponde "
                    f"al tablero del proyecto '{project_id}'."
                )

            return project_id, metadata

        metadata_by_project = {}

        with ThreadPoolExecutor(
            max_workers=min(3, len(projects_to_fetch))
        ) as executor:

            for project_id, metadata in executor.map(
                fetch_metadata,
                projects_to_fetch,
            ):
                metadata_by_project[project_id] = metadata

        return metadata_by_project


    def plan(
      self,
      question: str,
      catalog: dict[str, dict] | None = None,
    ) -> QueryPlan:

      # Compatibilidad con scripts existentes:
      # si no se proporciona catálogo, se descubre normalmente.
      if catalog is None:
          catalog = self.project_catalog_service.get_catalog()

      
      catalog_prompt = build_project_catalog_prompt(
          catalog
      )

      # Recuperar metadata real de los tableros Monday
      # presentes en el catálogo.
      
      metadata_start = time.perf_counter()

      monday_metadata = self.get_monday_metadata_context(
          catalog
      )

      print(
          "[PLANNER] Metadata Monday: "
          f"{time.perf_counter() - metadata_start:.2f}s"
      )

      monday_prompt = build_monday_metadata_prompt(
          monday_metadata
      )

      # El Planner recibe el catálogo de proyectos
      # y la estructura técnica de Monday.
      system_prompt = (
          PLANNER_SYSTEM_PROMPT
          + "\n\n"
          + catalog_prompt
          + "\n\n"
          + monday_prompt
      )

      llm_start = time.perf_counter()
      
      response = self.client.responses.parse(
          model=self.model,
          input=[
              {
                  "role": "system",
                  "content": system_prompt,
              },
              {
                  "role": "user",
                  "content": question,
              },
          ],
          text_format=QueryPlan,
      )
      print(
          "[PLANNER] OpenAI responses.parse: "
          f"{time.perf_counter() - llm_start:.2f}s"
      )
      return response.output_parsed
