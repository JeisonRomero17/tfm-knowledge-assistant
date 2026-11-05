import re
import unicodedata

from backend.app.connectors.monday import (
    get_boards,
    get_board,
    get_board_metadata_only,
)
from backend.app.services.monday_normalizer import (
    normalize_board,
)

from backend.app.services.project_catalog_service import (
    extract_monday_project_domain,
)

import json
import time
# ============================================================
# Normalización textual
# ============================================================

STOPWORDS = {
    "de",
    "del",
    "la",
    "las",
    "el",
    "los",
    "un",
    "una",
    "y",
    "en",
    "que",
    "cual",
    "es",
    "esta",
    "para",
    "por",
    "con",
    "se",
    "su",
    "al",
    "proyecto",
    "estado",
}


def normalize_text(text: str | None) -> str:
    """
    Normaliza texto para comparaciones:
    - minúsculas
    - elimina tildes
    - elimina caracteres especiales
    - normaliza espacios
    """

    if not text:
        return ""

    text = text.lower()

    text = unicodedata.normalize(
        "NFD",
        text,
    )

    text = "".join(
        char
        for char in text
        if unicodedata.category(char) != "Mn"
    )

    text = re.sub(
        r"[^a-z0-9\s]",
        " ",
        text,
    )

    text = re.sub(
        r"\s+",
        " ",
        text,
    )

    return text.strip()


def tokenize(text: str | None) -> set[str]:
    """
    Convierte un texto en un conjunto de términos útiles.
    """

    normalized = normalize_text(text)

    return {
        token
        for token in normalized.split()
        if token not in STOPWORDS
    }


# ============================================================
# Ranking
# ============================================================

def calculate_score(
    query: str | None,
    item: dict,
) -> float:

    query_tokens = tokenize(query)

    task_tokens = tokenize(
        item.get("task")
    )

    description_tokens = tokenize(
        item.get("description")
    )

    if not query_tokens:
        return 1.0

    task_matches = len(
        query_tokens.intersection(
            task_tokens
        )
    )

    description_matches = len(
        query_tokens.intersection(
            description_tokens
        )
    )

    return (
        task_matches
        + 0.5 * description_matches
    )


def has_meaningful_query(
    query: str | None,
) -> bool:
    """
    Determina si la consulta contiene términos útiles
    para realizar ranking textual.

    Palabras genéricas relacionadas con la consulta de
    tareas no deben utilizarse para descartar resultados
    que ya cumplen los filtros estructurados.
    """

    generic_terms = {
        "tarea",
        "tareas",
        "actualmente",
        "actual",
        "curso",
        "estado",
        "estados",
        "prioridad",
        "prioridades",
        "pendiente",
        "pendientes",
    }

    query_tokens = tokenize(query)

    meaningful_tokens = (
        query_tokens - generic_terms
    )

    return bool(meaningful_tokens)


# ============================================================
# Servicio Monday
# ============================================================

class MondayService:
    
    def get_board_metadata(self, board_id: str) -> dict:
        """
        Obtiene y normaliza la metadata técnica de un tablero
        de Monday.

        Las etiquetas se recuperan de la configuración real
        de las columnas, no de los valores usados por las tareas.

        No interpreta reglas de negocio como "cerrado".
        """

        board = get_board_metadata_only(str(board_id))

        columns_metadata = []

        for column in board.get("columns", []):
            settings_raw = column.get("settings_str")

            # Monday devuelve la configuración como texto JSON.
            try:
                settings = json.loads(settings_raw or "{}")
            except (json.JSONDecodeError, TypeError):
                settings = {}

            # Las opciones tienen distinta estructura según
            # el tipo técnico de columna.
            column_type = column.get("type")
            labels_config = settings.get("labels", {})

            done_colors = {
                str(label_id)
                for label_id in settings.get("done_colors", [])
            }

            labels = []

            if (
                column_type == "status"
                and isinstance(labels_config, dict)
            ):
                for label_id, label_name in labels_config.items():
                    labels.append({
                        "id": str(label_id),
                        "name": label_name,
                        "is_done": str(label_id) in done_colors,
                    })

            elif (
                column_type == "dropdown"
                and isinstance(labels_config, list)
            ):
                for option in labels_config:
                    if not isinstance(option, dict):
                        continue

                    option_id = option.get("id")
                    option_name = option.get("name")

                    if (
                        option_id is None
                        or not isinstance(option_name, str)
                        or not option_name.strip()
                    ):
                        continue

                    labels.append({
                        "id": str(option_id),
                        "name": option_name,
                        "is_done": False,
                    })

            columns_metadata.append({
                "id": column.get("id"),
                "name": column.get("title"),
                "type": column.get("type"),
                "labels": labels,
            })

        return {
            "board_id": str(board.get("id")),
            "board_name": board.get("name"),
            "columns": columns_metadata,
        }

    
    def get_project_metadata(self, project: str) -> dict:
        """
        Descubre dinámicamente el tablero asociado a un proyecto
        y devuelve su metadata técnica.

        No utiliza IDs de tablero hardcodeados.
        """

        project_normalized = normalize_text(project)

        # Recuperamos los tableros disponibles en Monday.
        boards = get_boards()

        for board_summary in boards:

            # Obtenemos el dominio lógico desde la descripción.
            domain = extract_monday_project_domain(
                board_summary.get("description")
            )

            if not domain:
                continue

            # Identificamos el tablero correspondiente al proyecto.
            if normalize_text(domain) != project_normalized:
                continue

            # Reutilizamos el método que acabamos de validar.
            metadata = self.get_board_metadata(
                str(board_summary["id"])
            )

            metadata["project"] = domain

            return metadata

        from backend.app.connectors.monday import MondayProjectNotFoundError

        raise MondayProjectNotFoundError(
            f"No se encontró un tablero de Monday "
            f"asociado al proyecto '{project}'."
        )

    def get_all_items(
        self,
        project: str | None = None,
        board_id: str | None = None,
    ) -> list[dict]:
        """
        Recupera y normaliza los items de Monday.

        Si recibe board_id y project, utiliza directamente
        el tablero descubierto en el catálogo.

        En caso contrario, mantiene el descubrimiento
        dinámico tradicional.
        """

        # Ruta optimizada: tablero ya identificado
        if board_id is not None and project is not None:

            board = get_board(str(board_id))
            board["domain"] = project

            return normalize_board(board)

        # Ruta tradicional, compatible con otros scripts
        boards = get_boards()
        all_items = []

        project_normalized = (
            normalize_text(project)
            if project
            else None
        )

        for board_summary in boards:

            domain = extract_monday_project_domain(
                board_summary.get("description")
            )

            if not domain:
                continue

            if project_normalized:
                if normalize_text(domain) != project_normalized:
                    continue

            board = get_board(
                board_summary["id"]
            )

            board["domain"] = domain

            all_items.extend(
                normalize_board(board)
            )

        return all_items

    def search(
        self,
        query: str | None = None,
        project: str | None = None,
        status: str | None = None,
        priority: str | None = None,
        group: str | None = None,
        top_k: int = 3,
        board_id: str | None = None,
    ) -> dict:
        """
        Busca tareas de Monday aplicando primero filtros
        estructurados y posteriormente ranking textual.

        Parámetros:
        - query: texto relacionado con la tarea.
        - project: dominio lógico del proyecto.
        - status: estado de la tarea.
        - priority: prioridad de la tarea.
        - group: grupo de Monday.
        - top_k: máximo de resultados.
        """

        # top_k=0 vaciaría el resultado y un valor negativo descartaría
        # elementos del final. Se rechaza antes de consultar Monday.
        if (
            not isinstance(top_k, int)
            or isinstance(top_k, bool)
            or top_k < 1
        ):
            raise ValueError(
                "top_k debe ser un entero positivo."
            )

        items = self.get_all_items(
            project=project,
            board_id=board_id,
        )

        ranked_items = []

        for item in items:

            # ----------------------------------------------------
            # Filtro por proyecto
            # ----------------------------------------------------

            if project:

                project_normalized = normalize_text(
                    project
                )

                domain_normalized = normalize_text(
                    item.get("domain")
                )

                if (
                    project_normalized
                    != domain_normalized
                ):
                    continue

            # ----------------------------------------------------
            # Filtro por estado
            # ----------------------------------------------------

            if status:
                if (
                    normalize_text(
                        item.get("status")
                    )
                    != normalize_text(status)
                ):
                    continue

            # ----------------------------------------------------
            # Filtro por prioridad
            # ----------------------------------------------------

            if priority:
                if (
                    normalize_text(
                        item.get("priority")
                    )
                    != normalize_text(priority)
                ):
                    continue

            # ----------------------------------------------------
            # Filtro por grupo
            # ----------------------------------------------------

            if group:
                if (
                    normalize_text(
                        item.get("group")
                    )
                    != normalize_text(group)
                ):
                    continue

            # ----------------------------------------------------
            # Ranking textual
            # ----------------------------------------------------

            if has_meaningful_query(query):

                score = calculate_score(
                    query,
                    item,
                )

                if score <= 0:
                    continue

            else:

                # Los filtros estructurados ya determinan
                # qué tareas cumplen la consulta.
                score = 1.0

            ranked_items.append({
                **item,
                "score": round(score, 4),
            })

        ranked_items.sort(
            key=lambda item: item["score"],
            reverse=True,
        )

        # ============================================================
        # Límite de resultados
        # ============================================================

        # Solo aplicamos top_k cuando existe una consulta textual
        # significativa sobre la cual se realizó ranking.
        #
        # Si la consulta es puramente estructurada, por ejemplo:
        #
        #   status = "En curso"
        #   query = None
        #
        # deben devolverse todos los elementos que cumplen los filtros.

        matching_count = len(ranked_items)
        text_search = has_meaningful_query(query)
        if text_search:
            ranked_items = ranked_items[:top_k]

        return {
            "source": "monday",
            "query": query,
            "project": project,
            "board_id": board_id,
            # count es el total de coincidencias; items puede estar limitado.
            "count": matching_count,
            "returned_count": len(ranked_items),
            "truncated": len(ranked_items) < matching_count,
            "text_search": query if text_search else None,
            "applied_criteria": [
                {"column": label, "operator": "eq", "values": [value]}
                for label, value in (("Estado", status), ("Prioridad", priority), ("Grupo", group))
                if value
            ],
            "filters": {
                "project": project,
                "status": status,
                "priority": priority,
                "group": group,
            },
            "items": ranked_items,
        }

    
    def search_by_column_filters(
        self,
        project: str,
        board_id: str,
        filters: list[dict],
    ) -> dict:
        """
        Busca tareas utilizando IDs reales de columnas
        y etiquetas de Monday.

        Aplica AND entre columnas y OR entre etiquetas
        de una misma columna.

        No utiliza nombres fijos de columnas.
        """

        # Evitar consultas sin filtros confirmados.
        if not filters:
            raise ValueError(
                "Se requiere al menos un filtro estructurado."
            )

        # Validar la estructura antes de consultar Monday.
        for column_filter in filters:
            if (
                not isinstance(column_filter, dict)
                or not isinstance(
                    column_filter.get("column_id"), str
                )
                or not isinstance(
                    column_filter.get("label_ids"), list
                )
                or not column_filter["label_ids"]
                or not all(
                    isinstance(label_id, str)
                    for label_id in column_filter["label_ids"]
                )
            ):
                raise ValueError(
                    "La estructura de filtros es inválida."
                )

        # Recuperar los datos originales del tablero,
        # conservando los valores de cada columna.
        start_board = time.perf_counter()
        board = get_board(str(board_id))
        print(
            f"[MONDAY SEARCH] get_board: "
            f"{time.perf_counter() - start_board:.2f}s"
        )
        
        # Comprobar que el tablero corresponde al proyecto.
        actual_domain = extract_monday_project_domain(
            board.get("description")
        )

        if (
            not actual_domain
            or normalize_text(actual_domain)
            != normalize_text(project)
        ):
            raise ValueError(
                "El tablero no corresponde al proyecto solicitado."
            )

        # Compatible con la estructura actual del conector.
        items = board.get("items_page", {}).get("items", [])

        if not items:
            items = board.get("items", [])

        # Identificar la columna de estado mediante su metadata técnica.
        # No se utiliza un ID fijo ni se confunde con Prioridad.
        status_columns = [
            column
            for column in board.get("columns", [])
            if (
                column.get("type") == "status"
                and normalize_text(column.get("title")) == "estado"
            )
        ]

        # Si la columna no es identificable de forma única,
        # no inferimos un estado.
        status_column_id = (
            str(status_columns[0]["id"])
            if len(status_columns) == 1
            else None
        )

        applied_criteria = []
        columns_by_id = {str(c["id"]): c for c in board.get("columns", [])}
        for selected in filters:
            column = columns_by_id.get(str(selected["column_id"]), {})
            settings = column.get("settings_str") or {}
            if isinstance(settings, str):
                try:
                    settings = json.loads(settings)
                except (ValueError, TypeError):
                    settings = {}
            settings = settings if isinstance(settings, dict) else {}
            labels = settings.get("labels", {})
            if isinstance(labels, list):
                labels = {
                    str(x["id"]): x["name"] for x in labels
                    if isinstance(x, dict) and "id" in x
                    and isinstance(x.get("name"), str)
                }
            elif isinstance(labels, dict):
                labels = {str(k): v for k, v in labels.items() if isinstance(v, str)}
            else:
                labels = {}
            applied_criteria.append({
                "column": column.get("title", selected["column_id"]),
                "operator": "in",
                "values": [labels.get(str(i), f"ID {i}") for i in selected["label_ids"]],
            })

        matching_items = []

        for item in items:
            # Indexar los valores por ID de columna.
            values_by_column = {
                str(value["id"]): value
                for value in item.get("column_values", [])
            }

            matches_all_filters = True

            for column_filter in filters:
                column_id = column_filter["column_id"]
                accepted_ids = set(column_filter["label_ids"])

                column_value = values_by_column.get(column_id)

                if column_value is None:
                    matches_all_filters = False
                    break

                # Recuperar los IDs seleccionados según
                # el tipo técnico de la columna.
                column_type = column_value.get("type")

                try:
                    raw_value = column_value.get("value")

                    parsed_value = (
                        json.loads(raw_value or "{}")
                        if isinstance(raw_value, (str, type(None)))
                        else raw_value
                    )
                except (TypeError, ValueError):
                    matches_all_filters = False
                    break

                if not isinstance(parsed_value, dict):
                    matches_all_filters = False
                    break

                if column_type == "status":
                    index = parsed_value.get("index")
                    selected_ids = (
                        [] if index is None else [index]
                    )

                elif column_type == "dropdown":
                    selected_ids = parsed_value.get("ids", [])

                else:
                    matches_all_filters = False
                    break

                # Rechazar valores con una estructura inválida.
                if (
                    not isinstance(selected_ids, list)
                    or any(
                        isinstance(value, bool)
                        or not isinstance(value, (str, int))
                        for value in selected_ids
                    )
                ):
                    matches_all_filters = False
                    break

                actual_ids = {
                    str(value)
                    for value in selected_ids
                }

                # Basta una opción coincidente dentro de
                # esta columna: OR entre opciones.
                # El bucle conserva AND entre columnas.
                if not actual_ids.intersection(accepted_ids):
                    matches_all_filters = False
                    break

            if matches_all_filters:
                status_value = (
                    values_by_column.get(status_column_id)
                    if status_column_id
                    else None
                )

                matching_items.append({
                    **item,
                    "status": (
                        status_value.get("text")
                        if status_value
                        else None
                    ),
                })

        print(
            f"[MONDAY SEARCH] Items recuperados: {len(items)}, "
            f"coincidencias: {len(matching_items)}"
        )
        
        return {
            "source": "monday",
            "project": project,
            "board_id": str(board_id),
            "filters": filters,
            "applied_criteria": applied_criteria,
            "count": len(matching_items),
            # El tablero se pagina completo: se devuelven todas las coincidencias.
            "returned_count": len(matching_items),
            "truncated": False,
            "items": matching_items,
        }
