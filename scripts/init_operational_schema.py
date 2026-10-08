from backend.app.repositories.vector_repository import (
    get_connection,
)


DDL = """
-- ============================================================
-- SCHEMA SUPPORT
-- ============================================================

CREATE SCHEMA IF NOT EXISTS support;


-- ============================================================
-- ATLAS - FACTURACIÓN
-- ============================================================

CREATE TABLE IF NOT EXISTS public.customers (
    customer_id SERIAL PRIMARY KEY,
    customer_code VARCHAR(20) NOT NULL UNIQUE,
    customer_name VARCHAR(120) NOT NULL,
    tax_id VARCHAR(20) NOT NULL UNIQUE,
    country VARCHAR(50) NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE
);


CREATE TABLE IF NOT EXISTS public.invoices (
    invoice_id SERIAL PRIMARY KEY,
    invoice_number VARCHAR(30) NOT NULL UNIQUE,

    customer_id INTEGER NOT NULL
        REFERENCES public.customers(customer_id),

    issue_date DATE NOT NULL,
    currency VARCHAR(10) NOT NULL,
    total_amount NUMERIC(12, 2) NOT NULL,

    status VARCHAR(30) NOT NULL,

    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,

    CONSTRAINT chk_invoice_amount
        CHECK (total_amount >= 0)
);


CREATE TABLE IF NOT EXISTS public.invoice_items (
    invoice_item_id SERIAL PRIMARY KEY,

    invoice_id INTEGER NOT NULL
        REFERENCES public.invoices(invoice_id),

    description VARCHAR(200) NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price NUMERIC(12, 2) NOT NULL,

    CONSTRAINT chk_invoice_item_quantity
        CHECK (quantity > 0),

    CONSTRAINT chk_invoice_item_price
        CHECK (unit_price >= 0)
);


CREATE TABLE IF NOT EXISTS public.processing_attempts (
    attempt_id SERIAL PRIMARY KEY,

    invoice_id INTEGER NOT NULL
        REFERENCES public.invoices(invoice_id),

    attempt_number INTEGER NOT NULL,
    attempt_type VARCHAR(20) NOT NULL,
    result VARCHAR(30) NOT NULL,

    error_code VARCHAR(50),
    error_message VARCHAR(250),

    attempted_at TIMESTAMP NOT NULL,

    CONSTRAINT chk_attempt_number
        CHECK (attempt_number > 0),

    CONSTRAINT uq_invoice_attempt
        UNIQUE (invoice_id, attempt_number)
);


CREATE TABLE IF NOT EXISTS public.manual_reviews (
    review_id SERIAL PRIMARY KEY,

    invoice_id INTEGER NOT NULL
        REFERENCES public.invoices(invoice_id),

    review_status VARCHAR(30) NOT NULL,
    reason VARCHAR(250),

    requested_at TIMESTAMP NOT NULL,
    resolved_at TIMESTAMP
);


-- ============================================================
-- BOREAL - INVENTARIO / WMS
-- ============================================================

CREATE TABLE IF NOT EXISTS public.warehouses (
    warehouse_id SERIAL PRIMARY KEY,
    warehouse_code VARCHAR(20) NOT NULL UNIQUE,
    warehouse_name VARCHAR(100) NOT NULL,
    city VARCHAR(80) NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE
);


CREATE TABLE IF NOT EXISTS public.products (
    product_id SERIAL PRIMARY KEY,
    sku VARCHAR(30) NOT NULL UNIQUE,
    product_name VARCHAR(120) NOT NULL,
    category VARCHAR(80) NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE
);


CREATE TABLE IF NOT EXISTS public.inventory (
    inventory_id SERIAL PRIMARY KEY,

    warehouse_id INTEGER NOT NULL
        REFERENCES public.warehouses(warehouse_id),

    product_id INTEGER NOT NULL
        REFERENCES public.products(product_id),

    quantity INTEGER NOT NULL,
    updated_at TIMESTAMP NOT NULL,

    CONSTRAINT chk_inventory_quantity
        CHECK (quantity >= 0),

    CONSTRAINT uq_inventory_location
        UNIQUE (warehouse_id, product_id)
);


CREATE TABLE IF NOT EXISTS public.movements (
    movement_id SERIAL PRIMARY KEY,
    movement_number VARCHAR(30) NOT NULL UNIQUE,

    warehouse_id INTEGER NOT NULL
        REFERENCES public.warehouses(warehouse_id),

    product_id INTEGER NOT NULL
        REFERENCES public.products(product_id),

    movement_type VARCHAR(20) NOT NULL,
    quantity INTEGER NOT NULL,
    status VARCHAR(30) NOT NULL,

    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,

    CONSTRAINT chk_movement_quantity
        CHECK (quantity > 0)
);


CREATE TABLE IF NOT EXISTS public.movement_attempts (
    attempt_id SERIAL PRIMARY KEY,

    movement_id INTEGER NOT NULL
        REFERENCES public.movements(movement_id),

    attempt_number INTEGER NOT NULL,
    result VARCHAR(30) NOT NULL,

    error_code VARCHAR(50),
    error_message VARCHAR(250),

    attempted_at TIMESTAMP NOT NULL,

    CONSTRAINT chk_movement_attempt_number
        CHECK (attempt_number > 0),

    CONSTRAINT uq_movement_attempt
        UNIQUE (movement_id, attempt_number)
);


-- ============================================================
-- COBALTO - SOPORTE / CRM
-- ============================================================

CREATE TABLE IF NOT EXISTS support.customers (
    customer_id SERIAL PRIMARY KEY,
    customer_code VARCHAR(20) NOT NULL UNIQUE,
    customer_name VARCHAR(120) NOT NULL,
    email VARCHAR(150),
    active BOOLEAN NOT NULL DEFAULT TRUE
);


CREATE TABLE IF NOT EXISTS support.agents (
    agent_id SERIAL PRIMARY KEY,
    agent_code VARCHAR(20) NOT NULL UNIQUE,
    agent_name VARCHAR(120) NOT NULL,
    team VARCHAR(80) NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE
);


CREATE TABLE IF NOT EXISTS support.cases (
    case_id SERIAL PRIMARY KEY,
    case_number VARCHAR(30) NOT NULL UNIQUE,

    customer_id INTEGER NOT NULL
        REFERENCES support.customers(customer_id),

    assigned_agent_id INTEGER
        REFERENCES support.agents(agent_id),

    title VARCHAR(180) NOT NULL,
    priority VARCHAR(20) NOT NULL,
    status VARCHAR(30) NOT NULL,

    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    closed_at TIMESTAMP
);


CREATE TABLE IF NOT EXISTS support.case_events (
    event_id SERIAL PRIMARY KEY,

    case_id INTEGER NOT NULL
        REFERENCES support.cases(case_id),

    event_type VARCHAR(30) NOT NULL,
    description VARCHAR(250),
    event_at TIMESTAMP NOT NULL
);


CREATE TABLE IF NOT EXISTS support.case_reopenings (
    reopening_id SERIAL PRIMARY KEY,

    case_id INTEGER NOT NULL
        REFERENCES support.cases(case_id),

    reason VARCHAR(250) NOT NULL,
    reopened_at TIMESTAMP NOT NULL,

    resolved_at TIMESTAMP
);
"""


def main():

    connection = get_connection()

    try:

        with connection.cursor() as cursor:
            cursor.execute(DDL)

        connection.commit()

        print(
            "Esquema operacional creado correctamente."
        )

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    main()