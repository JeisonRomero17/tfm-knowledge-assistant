import os

import requests
from dotenv import load_dotenv

import time
# ============================================================
# Configuración
# ============================================================

load_dotenv()

MONDAY_API_TOKEN = os.getenv("MONDAY_API_TOKEN")
MONDAY_API_URL = "https://api.monday.com/v2"

MONDAY_TIMEOUT_SECONDS = 30
MONDAY_MAX_ATTEMPTS = 3
MONDAY_RETRY_DELAY_SECONDS = 1.0

class MondayExternalError(RuntimeError):
    """
    Error controlado producido al comunicarse con Monday.
    """

    def __init__(
        self,
        message: str,
        retryable: bool,
        status_code: int | None = None,
        error_type: str | None = None,
    ):
        super().__init__(message)

        self.retryable = retryable
        self.status_code = status_code
        self.error_type = error_type


class MondayResourceNotFoundError(RuntimeError):
    """
    Monday respondió, pero el recurso pedido no existe o el token no tiene
    acceso (por ejemplo, un tablero eliminado). No es una caída ni se
    corrige reintentando.
    """

    def __init__(self, message: str, resource_id: str | None = None):
        super().__init__(message)
        self.resource_id = resource_id


class MondayProjectNotFoundError(MondayResourceNotFoundError, ValueError):
    """Ningún tablero declara el proyecto. Conserva el contrato ValueError."""


class MondayConfigurationError(ValueError):
    """
    La configuración local de Monday no permite consultar la fuente.
    No es una caída del servicio: reintentar no la corrige.
    """

# ============================================================
# Cliente GraphQL
# ============================================================

def _execute_monday_query_once(
    query: str,
    variables: dict | None = None,
) -> dict:
    """
    Ejecuta una consulta GraphQL contra Monday
    y clasifica los errores externos.
    """

    if not MONDAY_API_TOKEN:
        raise MondayConfigurationError(
            "No se encontró MONDAY_API_TOKEN "
            "en el archivo .env"
        )

    headers = {
        "Authorization": MONDAY_API_TOKEN,
        "Content-Type": "application/json",
    }

    payload = {
        "query": query,
        "variables": variables or {},
    }

    try:

        # Medir exclusivamente la solicitud HTTP a Monday.
        http_start = time.perf_counter()

        response = requests.post(
            MONDAY_API_URL,
            headers=headers,
            json=payload,
            timeout=MONDAY_TIMEOUT_SECONDS,
        )

        http_elapsed = time.perf_counter() - http_start

        print(
            f"[MONDAY HTTP] "
            f"Duración={http_elapsed:.2f}s, "
            f"Status={response.status_code}"
        )

        response.raise_for_status()

    except requests.Timeout as error:

        raise MondayExternalError(
            message=(
                "Timeout al comunicarse con Monday."
            ),
            retryable=True,
            error_type="timeout",
        ) from error

    except requests.ConnectionError as error:

        raise MondayExternalError(
            message=(
                "Error de conexión con Monday."
            ),
            retryable=True,
            error_type="connection_error",
        ) from error

    except requests.HTTPError as error:

        status_code = (
            error.response.status_code
            if error.response is not None
            else None
        )

        retryable = (
            status_code == 429
            or (
                status_code is not None
                and 500 <= status_code <= 599
            )
        )

        raise MondayExternalError(
            message=(
                "Error HTTP de Monday"
                + (
                    f" ({status_code})."
                    if status_code is not None
                    else "."
                )
            ),
            retryable=retryable,
            status_code=status_code,
            error_type="http_error",
        ) from error

    except requests.RequestException as error:

        raise MondayExternalError(
            message=(
                "Error inesperado de comunicación "
                "con Monday."
            ),
            retryable=False,
            error_type="request_error",
        ) from error

    try:

        result = response.json()

    except ValueError as error:

        raise MondayExternalError(
            message=(
                "Monday devolvió una respuesta JSON inválida."
            ),
            retryable=False,
            error_type="invalid_response",
        ) from error

    # ========================================================
    # Errores GraphQL
    # ========================================================

    errors = result.get(
        "errors"
    )

    if errors:

        raise MondayExternalError(
            message=(
                "Monday GraphQL error: "
                f"{errors}"
            ),
            retryable=False,
            status_code=response.status_code,
            error_type="graphql_error",
        )

    if "data" not in result:

        raise MondayExternalError(
            message=(
                "Monday devolvió una respuesta "
                "sin el campo data."
            ),
            retryable=False,
            status_code=response.status_code,
            error_type="invalid_response",
        )

    return result["data"]

def execute_monday_query(
    query: str,
    variables: dict | None = None,
    max_attempts: int = MONDAY_MAX_ATTEMPTS,
    retry_delay_seconds: float = MONDAY_RETRY_DELAY_SECONDS,
) -> dict:
    """
    Ejecuta una consulta GraphQL contra Monday aplicando
    reintentos únicamente ante errores temporales.
    """

    last_error = None

    for attempt in range(
        1,
        max_attempts + 1,
    ):

        try:

            return _execute_monday_query_once(
                query=query,
                variables=variables,
            )

        except MondayExternalError as error:

            last_error = error

            # Error definitivo: no tiene sentido reintentar.
            if not error.retryable:
                raise

            # Se agotaron los intentos.
            if attempt >= max_attempts:
                raise

            delay = (
                retry_delay_seconds
                * (2 ** (attempt - 1))
            )

            time.sleep(
                delay
            )

    # Salvaguarda defensiva.
    if last_error is not None:
        raise last_error

    raise RuntimeError(
        "No fue posible ejecutar la consulta Monday."
    )

# ============================================================
# Boards
# ============================================================

def get_boards() -> list[dict]:
    """
    Recupera todos los boards accesibles para el usuario
    asociado al token de Monday.

    La API de Monday pagina los boards mediante los
    argumentos page y limit.
    """

    query = """
    query GetBoards(
        $limit: Int!,
        $page: Int!
    ) {
        boards(
            limit: $limit,
            page: $page
        ) {
            id
            name
            description
            state
            board_kind
        }
    }
    """

    limit = 100
    page = 1

    all_boards = []

    while True:

        data = execute_monday_query(
            query,
            {
                "limit": limit,
                "page": page,
            },
        )

        boards = data.get(
            "boards",
            [],
        )

        all_boards.extend(
            boards
        )

        # Si Monday devuelve menos elementos que el
        # límite solicitado, hemos llegado a la última
        # página.
        if len(boards) < limit:
            break

        page += 1

    return all_boards

# ============================================================
# Detalle de un board
# ============================================================

def get_board(board_id: str) -> dict:
    """
    Recupera la estructura completa de un board
    y pagina todos sus items utilizando el cursor
    proporcionado por Monday.
    """

    # ========================================================
    # 1. Recuperar estructura del board y primera página
    # ========================================================

    query = """
    query GetBoard($boardIds: [ID!]!) {
        boards(ids: $boardIds) {
            id
            name
            description

            groups {
                id
                title
            }

            columns {
                id
                title
                type
                settings_str
            }

            items_page(limit: 100) {
                cursor

                items {
                    id
                    name
                    url

                    group {
                        id
                        title
                    }

                    column_values {
                        id
                        text
                        type
                        value

                        ... on DependencyValue {
                            display_value
                            linked_item_ids

                            linked_items {
                                id
                                name
                            }
                        }
                    }
                }
            }
        }
    }
    """

    variables = {
        "boardIds": [board_id],
    }

    data = execute_monday_query(
        query,
        variables,
    )

    boards = data.get(
        "boards",
        [],
    )

    if not boards:
        raise MondayResourceNotFoundError(
            f"No se encontró el board "
            f"{board_id}",
            resource_id=str(board_id),
        )

    board = boards[0]

    items_page = board.get(
        "items_page",
        {},
    )

    all_items = list(
        items_page.get(
            "items",
            [],
        )
    )

    cursor = items_page.get(
        "cursor"
    )

    # ========================================================
    # 2. Recuperar páginas siguientes
    # ========================================================

    next_page_query = """
    query GetNextItems($cursor: String!) {
        next_items_page(
            limit: 100,
            cursor: $cursor
        ) {
            cursor

            items {
                id
                name
                url

                group {
                    id
                    title
                }

                column_values {
                    id
                    text
                    type
                    value

                    ... on DependencyValue {
                        display_value
                        linked_item_ids

                        linked_items {
                            id
                            name
                        }
                    }
                }
            }
        }
    }
    """

    while cursor:

        next_data = execute_monday_query(
            next_page_query,
            {
                "cursor": cursor,
            },
        )

        next_page = next_data.get(
            "next_items_page",
            {},
        )

        next_items = next_page.get(
            "items",
            [],
        )

        all_items.extend(
            next_items
        )

        cursor = next_page.get(
            "cursor"
        )

    # ========================================================
    # 3. Mantener la estructura esperada por el normalizer
    # ========================================================

    board["items_page"] = {
        "cursor": None,
        "items": all_items,
    }

    return board


def get_board_metadata_only(board_id: str) -> dict:
    """
    Recupera únicamente la configuración actual
    del tablero de Monday.

    No descarga tareas, grupos ni dependencias.
    No utiliza caché.
    """

    query = """
    query GetBoardMetadata($boardIds: [ID!]!) {
        boards(ids: $boardIds) {
            id
            name

            columns {
                id
                title
                type
                settings_str
            }
        }
    }
    """

    data = execute_monday_query(
        query,
        {"boardIds": [str(board_id)]},
    )

    boards = data.get("boards", [])

    if not boards:
        raise MondayResourceNotFoundError(
            f"No se encontró el tablero {board_id}",
            resource_id=str(board_id),
        )

    return boards[0]
