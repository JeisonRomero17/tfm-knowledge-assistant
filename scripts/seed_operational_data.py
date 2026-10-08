from datetime import datetime, timedelta

from backend.app.repositories.vector_repository import (
    get_connection,
)


# ============================================================
# ATLAS
# ============================================================

ATLAS_CUSTOMERS = [
    ("ATL-C001", "Comercial Andina", "20100000001", "Perú", True),
    ("ATL-C002", "Distribuidora Norte", "20100000002", "Perú", True),
    ("ATL-C003", "Servicios del Pacífico", "20100000003", "Perú", True),
    ("ATL-C004", "Corporación Lima", "20100000004", "Perú", True),
    ("ATL-C005", "Grupo Central", "20100000005", "Perú", True),
    ("ATL-C006", "Inversiones Sur", "20100000006", "Perú", True),
    ("ATL-C007", "Comercial del Norte", "20100000007", "Perú", True),
    ("ATL-C008", "Grupo Andino", "20100000008", "Perú", True),
    ("ATL-C009", "Corporación Pacífico", "20100000009", "Perú", True),
    ("ATL-C010", "Servicios Integrales", "20100000010", "Perú", True),
    ("ATL-C011", "Distribuciones Lima", "20100000011", "Perú", True),
    ("ATL-C012", "Comercial Sur", "20100000012", "Perú", True),
]


def seed_atlas(cursor):

    # --------------------------------------------------------
    # Clientes
    # --------------------------------------------------------

    cursor.executemany(
        """
        INSERT INTO public.customers (
            customer_code,
            customer_name,
            tax_id,
            country,
            active
        )
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (customer_code)
        DO UPDATE SET
            customer_name = EXCLUDED.customer_name,
            tax_id = EXCLUDED.tax_id,
            country = EXCLUDED.country,
            active = EXCLUDED.active;
        """,
        ATLAS_CUSTOMERS,
    )

    cursor.execute(
        """
        SELECT customer_id, customer_code
        FROM public.customers;
        """
    )

    customer_ids = {
        code: customer_id
        for customer_id, code in cursor.fetchall()
    }

    # --------------------------------------------------------
    # Facturas
    # --------------------------------------------------------

    statuses = [
        "PROCESSED",
        "PROCESSED",
        "REJECTED",
        "PENDING",
        "REJECTED",
    ]

    currencies = [
        "PEN",
        "PEN",
        "USD",
    ]

    base_date = datetime(
        2026,
        9,
        1,
        8,
        0,
    )

    invoices = []

    for index in range(1, 31):

        customer_number = (
            (index - 1)
            % len(ATLAS_CUSTOMERS)
        ) + 1

        customer_code = (
            f"ATL-C{customer_number:03d}"
        )

        status = statuses[
            (index - 1) % len(statuses)
        ]

        currency = currencies[
            (index - 1) % len(currencies)
        ]

        issue_date = (
            base_date
            + timedelta(days=index - 1)
        )

        total_amount = (
            500
            + index * 137.50
        )

        invoices.append(
            (
                f"INV-{1000 + index}",
                customer_ids[customer_code],
                issue_date.date(),
                currency,
                total_amount,
                status,
                issue_date,
                issue_date
                + timedelta(minutes=15),
            )
        )

    cursor.executemany(
        """
        INSERT INTO public.invoices (
            invoice_number,
            customer_id,
            issue_date,
            currency,
            total_amount,
            status,
            created_at,
            updated_at
        )
        VALUES (
            %s, %s, %s, %s,
            %s, %s, %s, %s
        )
        ON CONFLICT (invoice_number)
        DO UPDATE SET
            customer_id = EXCLUDED.customer_id,
            issue_date = EXCLUDED.issue_date,
            currency = EXCLUDED.currency,
            total_amount = EXCLUDED.total_amount,
            status = EXCLUDED.status,
            created_at = EXCLUDED.created_at,
            updated_at = EXCLUDED.updated_at;
        """,
        invoices,
    )

    cursor.execute(
        """
        SELECT invoice_id, invoice_number
        FROM public.invoices;
        """
    )

    invoice_ids = {
        number: invoice_id
        for invoice_id, number
        in cursor.fetchall()
    }

    # --------------------------------------------------------
    # Detalle de facturas
    # --------------------------------------------------------

    invoice_items = []

    for index in range(1, 31):

        invoice_number = (
            f"INV-{1000 + index}"
        )

        invoice_id = invoice_ids[
            invoice_number
        ]

        item_count = (
            (index % 3) + 2
        )

        for item_index in range(
            1,
            item_count + 1,
        ):

            invoice_items.append(
                (
                    invoice_id,
                    (
                        f"Concepto {item_index} "
                        f"de {invoice_number}"
                    ),
                    item_index,
                    100 + index * 10,
                )
            )

    # Como no tenemos una clave natural UNIQUE para invoice_items,
    # reconstruimos únicamente los detalles del dataset sintético.

    cursor.execute(
        """
        DELETE FROM public.invoice_items;
        """
    )

    cursor.executemany(
        """
        INSERT INTO public.invoice_items (
            invoice_id,
            description,
            quantity,
            unit_price
        )
        VALUES (%s, %s, %s, %s);
        """,
        invoice_items,
    )

    # --------------------------------------------------------
    # Intentos de procesamiento
    # --------------------------------------------------------

    cursor.execute(
        """
        DELETE FROM public.processing_attempts;
        """
    )

    processing_attempts = []

    for index in range(1, 31):

        invoice_number = (
            f"INV-{1000 + index}"
        )

        invoice_id = invoice_ids[
            invoice_number
        ]

        # Patrón determinista:
        # algunas facturas tienen 1, 2, 3 o 4 intentos.
        attempt_count = (
            (index % 4) + 1
        )

        for attempt in range(
            1,
            attempt_count + 1,
        ):

            is_last = (
                attempt == attempt_count
            )

            invoice_status = statuses[
                (index - 1) % len(statuses)
            ]

            if (
                is_last
                and invoice_status
                == "PROCESSED"
            ):
                result = "SUCCESS"
                error_code = None
                error_message = None

            else:
                result = "REJECTED"
                error_code = "BUSINESS_ERROR"
                error_message = (
                    "Validación funcional rechazada"
                )

            processing_attempts.append(
                (
                    invoice_id,
                    attempt,
                    "FUNCTIONAL",
                    result,
                    error_code,
                    error_message,
                    (
                        base_date
                        + timedelta(
                            days=index - 1,
                            minutes=attempt * 10,
                        )
                    ),
                )
            )

    cursor.executemany(
        """
        INSERT INTO public.processing_attempts (
            invoice_id,
            attempt_number,
            attempt_type,
            result,
            error_code,
            error_message,
            attempted_at
        )
        VALUES (
            %s, %s, %s, %s,
            %s, %s, %s
        );
        """,
        processing_attempts,
    )

    # --------------------------------------------------------
    # Revisiones manuales
    # --------------------------------------------------------

    cursor.execute(
        """
        DELETE FROM public.manual_reviews;
        """
    )

    manual_reviews = []

    review_invoices = [
        3,
        5,
        8,
        10,
        13,
        15,
        18,
        20,
        23,
        25,
    ]

    for index, invoice_index in enumerate(
        review_invoices,
        start=1,
    ):

        invoice_number = (
            f"INV-{1000 + invoice_index}"
        )

        invoice_id = invoice_ids[
            invoice_number
        ]

        requested_at = (
            base_date
            + timedelta(
                days=invoice_index - 1,
                hours=2,
            )
        )

        review_status = (
            "PENDING"
            if index % 3 == 0
            else "RESOLVED"
        )

        resolved_at = (
            None
            if review_status == "PENDING"
            else requested_at
            + timedelta(hours=4)
        )

        manual_reviews.append(
            (
                invoice_id,
                review_status,
                (
                    "Factura derivada a "
                    "revisión manual"
                ),
                requested_at,
                resolved_at,
            )
        )

    cursor.executemany(
        """
        INSERT INTO public.manual_reviews (
            invoice_id,
            review_status,
            reason,
            requested_at,
            resolved_at
        )
        VALUES (%s, %s, %s, %s, %s);
        """,
        manual_reviews,
    )


# ============================================================
# BOREAL
# ============================================================

WAREHOUSES = [
    ("WH-LIM-01", "Almacén Lima Norte", "Lima", True),
    ("WH-LIM-02", "Almacén Lima Sur", "Lima", True),
    ("WH-AQP-01", "Almacén Arequipa", "Arequipa", True),
    ("WH-TRU-01", "Almacén Trujillo", "Trujillo", True),
    ("WH-CUS-01", "Almacén Cusco", "Cusco", True),
]


def seed_boreal(cursor):

    cursor.executemany(
        """
        INSERT INTO public.warehouses (
            warehouse_code,
            warehouse_name,
            city,
            active
        )
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (warehouse_code)
        DO UPDATE SET
            warehouse_name = EXCLUDED.warehouse_name,
            city = EXCLUDED.city,
            active = EXCLUDED.active;
        """,
        WAREHOUSES,
    )

    products = [
        (
            f"SKU-{index:03d}",
            f"Producto {index:02d}",
            (
                "Electrónica"
                if index % 3 == 0
                else
                "Hogar"
                if index % 3 == 1
                else
                "Oficina"
            ),
            True,
        )
        for index in range(1, 21)
    ]

    cursor.executemany(
        """
        INSERT INTO public.products (
            sku,
            product_name,
            category,
            active
        )
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (sku)
        DO UPDATE SET
            product_name = EXCLUDED.product_name,
            category = EXCLUDED.category,
            active = EXCLUDED.active;
        """,
        products,
    )

    cursor.execute(
        """
        SELECT warehouse_id, warehouse_code
        FROM public.warehouses;
        """
    )

    warehouse_ids = {
        code: identifier
        for identifier, code
        in cursor.fetchall()
    }

    cursor.execute(
        """
        SELECT product_id, sku
        FROM public.products;
        """
    )

    product_ids = {
        sku: identifier
        for identifier, sku
        in cursor.fetchall()
    }

    # --------------------------------------------------------
    # Inventario
    # --------------------------------------------------------

    cursor.execute(
        """
        DELETE FROM public.inventory;
        """
    )

    inventory_rows = []

    # 12 productos por almacén = 60 registros.
    for warehouse_index, warehouse in enumerate(
        WAREHOUSES
    ):

        warehouse_code = warehouse[0]

        for offset in range(12):

            product_number = (
                (
                    warehouse_index * 4
                    + offset
                )
                % 20
            ) + 1

            sku = (
                f"SKU-{product_number:03d}"
            )

            quantity = (
                warehouse_index * 13
                + offset * 7
            ) % 120

            inventory_rows.append(
                (
                    warehouse_ids[
                        warehouse_code
                    ],
                    product_ids[sku],
                    quantity,
                    datetime(
                        2026,
                        9,
                        22,
                        10,
                        0,
                    ),
                )
            )

    cursor.executemany(
        """
        INSERT INTO public.inventory (
            warehouse_id,
            product_id,
            quantity,
            updated_at
        )
        VALUES (%s, %s, %s, %s);
        """,
        inventory_rows,
    )

    # --------------------------------------------------------
    # Movimientos
    # --------------------------------------------------------

    cursor.execute(
        """
        DELETE FROM public.movement_attempts;
        """
    )

    cursor.execute(
        """
        DELETE FROM public.movements;
        """
    )

    movement_types = [
        "ENTRY",
        "EXIT",
        "TRANSFER",
    ]

    movement_statuses = [
        "PROCESSED",
        "ERROR",
        "PENDING",
        "PROCESSED",
        "ERROR",
    ]

    base_date = datetime(
        2026,
        9,
        1,
        7,
        0,
    )

    movements = []

    for index in range(1, 51):

        warehouse = WAREHOUSES[
            (index - 1)
            % len(WAREHOUSES)
        ][0]

        sku = (
            f"SKU-{((index - 1) % 20) + 1:03d}"
        )

        created_at = (
            base_date
            + timedelta(
                hours=index * 6,
            )
        )

        movements.append(
            (
                f"MOV-{2000 + index}",
                warehouse_ids[warehouse],
                product_ids[sku],
                movement_types[
                    (index - 1)
                    % len(movement_types)
                ],
                5 + (index * 3) % 70,
                movement_statuses[
                    (index - 1)
                    % len(movement_statuses)
                ],
                created_at,
                created_at
                + timedelta(minutes=20),
            )
        )

    cursor.executemany(
        """
        INSERT INTO public.movements (
            movement_number,
            warehouse_id,
            product_id,
            movement_type,
            quantity,
            status,
            created_at,
            updated_at
        )
        VALUES (
            %s, %s, %s, %s,
            %s, %s, %s, %s
        );
        """,
        movements,
    )

    cursor.execute(
        """
        SELECT movement_id, movement_number
        FROM public.movements;
        """
    )

    movement_ids = {
        number: identifier
        for identifier, number
        in cursor.fetchall()
    }

    # --------------------------------------------------------
    # Intentos WMS
    # --------------------------------------------------------

    attempts = []

    for index in range(1, 51):

        movement_id = movement_ids[
            f"MOV-{2000 + index}"
        ]

        attempt_count = (
            (index % 3) + 1
        )

        status = movement_statuses[
            (index - 1)
            % len(movement_statuses)
        ]

        for attempt in range(
            1,
            attempt_count + 1,
        ):

            if (
                attempt == attempt_count
                and status == "PROCESSED"
            ):
                result = "SUCCESS"
                error_code = None
                error_message = None

            else:
                result = "ERROR"
                error_code = "WMS_SYNC_ERROR"
                error_message = (
                    "Error durante sincronización WMS"
                )

            attempts.append(
                (
                    movement_id,
                    attempt,
                    result,
                    error_code,
                    error_message,
                    (
                        base_date
                        + timedelta(
                            hours=index * 6,
                            minutes=attempt * 5,
                        )
                    ),
                )
            )

    cursor.executemany(
        """
        INSERT INTO public.movement_attempts (
            movement_id,
            attempt_number,
            result,
            error_code,
            error_message,
            attempted_at
        )
        VALUES (%s, %s, %s, %s, %s, %s);
        """,
        attempts,
    )


# ============================================================
# COBALTO
# ============================================================

def seed_cobalto(cursor):

    customers = [
        (
            f"COB-C{index:03d}",
            f"Cliente Cobalto {index:02d}",
            f"cliente{index:02d}@example.com",
            True,
        )
        for index in range(1, 16)
    ]

    cursor.executemany(
        """
        INSERT INTO support.customers (
            customer_code,
            customer_name,
            email,
            active
        )
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (customer_code)
        DO UPDATE SET
            customer_name = EXCLUDED.customer_name,
            email = EXCLUDED.email,
            active = EXCLUDED.active;
        """,
        customers,
    )

    agents = [
        ("AG-001", "Ana Torres", "Nivel 1", True),
        ("AG-002", "Luis Mendoza", "Nivel 1", True),
        ("AG-003", "Carla Ruiz", "Nivel 2", True),
        ("AG-004", "Diego Salazar", "Nivel 2", True),
        ("AG-005", "María Vega", "Especialistas", True),
        ("AG-006", "José Castro", "Especialistas", True),
    ]

    cursor.executemany(
        """
        INSERT INTO support.agents (
            agent_code,
            agent_name,
            team,
            active
        )
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (agent_code)
        DO UPDATE SET
            agent_name = EXCLUDED.agent_name,
            team = EXCLUDED.team,
            active = EXCLUDED.active;
        """,
        agents,
    )

    cursor.execute(
        """
        SELECT customer_id, customer_code
        FROM support.customers;
        """
    )

    customer_ids = {
        code: identifier
        for identifier, code
        in cursor.fetchall()
    }

    cursor.execute(
        """
        SELECT agent_id, agent_code
        FROM support.agents;
        """
    )

    agent_ids = {
        code: identifier
        for identifier, code
        in cursor.fetchall()
    }

    # --------------------------------------------------------
    # Casos
    # --------------------------------------------------------

    cursor.execute(
        """
        DELETE FROM support.case_reopenings;
        """
    )

    cursor.execute(
        """
        DELETE FROM support.case_events;
        """
    )

    cursor.execute(
        """
        DELETE FROM support.cases;
        """
    )

    priorities = [
        "CRITICAL",
        "HIGH",
        "MEDIUM",
        "LOW",
    ]

    statuses = [
        "OPEN",
        "IN_PROGRESS",
        "CLOSED",
        "IN_PROGRESS",
        "OPEN",
    ]

    base_date = datetime(
        2026,
        9,
        1,
        8,
        0,
    )

    cases = []

    for index in range(1, 41):

        customer_code = (
            f"COB-C{((index - 1) % 15) + 1:03d}"
        )

        agent_code = (
            f"AG-{((index - 1) % 6) + 1:03d}"
        )

        created_at = (
            base_date
            + timedelta(hours=index * 8)
        )

        status = statuses[
            (index - 1)
            % len(statuses)
        ]

        closed_at = (
            created_at + timedelta(hours=10)
            if status == "CLOSED"
            else None
        )

        cases.append(
            (
                f"CAS-{3000 + index}",
                customer_ids[customer_code],
                agent_ids[agent_code],
                f"Solicitud de soporte {index:02d}",
                priorities[
                    (index - 1)
                    % len(priorities)
                ],
                status,
                created_at,
                (
                    closed_at
                    if closed_at
                    else created_at
                    + timedelta(hours=2)
                ),
                closed_at,
            )
        )

    cursor.executemany(
        """
        INSERT INTO support.cases (
            case_number,
            customer_id,
            assigned_agent_id,
            title,
            priority,
            status,
            created_at,
            updated_at,
            closed_at
        )
        VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s
        );
        """,
        cases,
    )

    cursor.execute(
        """
        SELECT case_id, case_number
        FROM support.cases;
        """
    )

    case_ids = {
        number: identifier
        for identifier, number
        in cursor.fetchall()
    }

    # --------------------------------------------------------
    # Eventos
    # --------------------------------------------------------

    events = []

    for index in range(1, 41):

        case_id = case_ids[
            f"CAS-{3000 + index}"
        ]

        created_at = (
            base_date
            + timedelta(hours=index * 8)
        )

        events.append(
            (
                case_id,
                "CREATED",
                "Caso registrado",
                created_at,
            )
        )

        events.append(
            (
                case_id,
                "ASSIGNED",
                "Caso asignado a agente",
                created_at
                + timedelta(minutes=15),
            )
        )

        if index % 5 == 0:
            events.append(
                (
                    case_id,
                    "COMMENT",
                    "Se solicitó información adicional",
                    created_at
                    + timedelta(hours=1),
                )
            )

    cursor.executemany(
        """
        INSERT INTO support.case_events (
            case_id,
            event_type,
            description,
            event_at
        )
        VALUES (%s, %s, %s, %s);
        """,
        events,
    )

    # --------------------------------------------------------
    # Reaperturas
    # --------------------------------------------------------

    reopened_cases = [
        4,
        8,
        12,
        16,
        20,
        24,
        28,
        32,
        36,
        40,
    ]

    reopenings = []

    for index in reopened_cases:

        case_id = case_ids[
            f"CAS-{3000 + index}"
        ]

        reopened_at = (
            base_date
            + timedelta(
                hours=index * 8 + 12,
            )
        )

        reopenings.append(
            (
                case_id,
                "El cliente reportó persistencia del problema",
                reopened_at,
                (
                    reopened_at
                    + timedelta(hours=3)
                    if index % 8 == 0
                    else None
                ),
            )
        )

    cursor.executemany(
        """
        INSERT INTO support.case_reopenings (
            case_id,
            reason,
            reopened_at,
            resolved_at
        )
        VALUES (%s, %s, %s, %s);
        """,
        reopenings,
    )


# ============================================================
# MAIN
# ============================================================

def main():

    connection = get_connection()

    try:

        with connection.cursor() as cursor:

            seed_atlas(cursor)
            seed_boreal(cursor)
            seed_cobalto(cursor)

        connection.commit()

        print(
            "Dataset operacional cargado correctamente."
        )

    except Exception:

        connection.rollback()
        raise

    finally:

        connection.close()


if __name__ == "__main__":
    main()