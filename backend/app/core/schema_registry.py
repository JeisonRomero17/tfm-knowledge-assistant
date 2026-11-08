# Zona de las columnas sin zona horaria cuando la documentación la declara. Solo estas: que una columna no
# figure aquí significa que su zona no está documentada, no que sea UTC.
TEMPORAL_COLUMN_ZONES = {
    "support.cases.created_at": {"time_zone": "UTC", "source": "Cobalto - Gestión de SLA (v6)"},
    "support.cases.closed_at": {"time_zone": "UTC", "source": "Cobalto - Gestión de SLA (v6)"},
}

SCHEMA_REGISTRY = {
    "atlas": {
        "name": "Proyecto Atlas",
        "description": (
            "Dominio de facturación electrónica. Contiene clientes, "
            "facturas, detalles de factura, intentos de procesamiento "
            "y revisiones manuales."
        ),

        "tables": {
            "public.customers": {
                "description": (
                    "Clientes asociados al proceso de facturación."
                ),
                "columns": {
                    "customer_code": "Código único del cliente.",
                    "customer_name": "Nombre del cliente.",
                    "tax_id": "Identificador tributario del cliente.",
                    "country": "País del cliente.",
                    "active": "Indica si el cliente está activo.",
                },
            },

            "public.invoices": {
                "description": (
                    "Facturas electrónicas procesadas por Atlas."
                ),
                "columns": {
                    "invoice_number": "Número único de factura.",
                    "customer_id": (
                        "Cliente asociado a la factura."
                    ),
                    "issue_date": "Fecha de emisión.",
                    "currency": "Moneda de la factura.",
                    "total_amount": "Importe total de la factura.",
                    "status": (
                        "Estado operacional actual de la factura."
                    ),
                    "created_at": "Fecha y hora de creación.",
                    "updated_at": "Fecha y hora de última actualización.",
                },
                "categorical_values": {
                    "currency": [
                        "PEN",
                        "USD",
                    ],
                    "status": [
                        "PROCESSED",
                        "REJECTED",
                        "PENDING",
                    ],
                },
            },

            "public.invoice_items": {
                "description": (
                    "Líneas o conceptos pertenecientes a una factura."
                ),
                "columns": {
                    "invoice_id": "Factura asociada.",
                    "description": "Descripción del concepto.",
                    "quantity": "Cantidad facturada.",
                    "unit_price": "Precio unitario.",
                },
            },

            "public.processing_attempts": {
                "description": (
                    "Intentos realizados para procesar una factura."
                ),
                "columns": {
                    "invoice_id": "Factura procesada.",
                    "attempt_number": (
                        "Número secuencial del intento."
                    ),
                    "attempt_type": "Tipo de intento.",
                    "result": "Resultado del intento.",
                    "error_code": (
                        "Código de error, cuando corresponde."
                    ),
                    "error_message": (
                        "Descripción del error, cuando corresponde."
                    ),
                    "attempted_at": (
                        "Fecha y hora en que se realizó el intento."
                    ),
                },
                "categorical_values": {
                    "attempt_type": [
                        "FUNCTIONAL",
                    ],
                    "result": [
                        "SUCCESS",
                        "REJECTED",
                    ],
                },
            },

            "public.manual_reviews": {
                "description": (
                    "Revisiones manuales asociadas a facturas."
                ),
                "columns": {
                    "invoice_id": "Factura revisada.",
                    "review_status": (
                        "Estado actual de la revisión."
                    ),
                    "reason": (
                        "Motivo por el que se solicitó la revisión."
                    ),
                    "requested_at": (
                        "Fecha y hora de solicitud."
                    ),
                    "resolved_at": (
                        "Fecha y hora de resolución."
                    ),
                },
                "categorical_values": {
                    "review_status": [
                        "PENDING",
                        "RESOLVED",
                    ],
                },
            },
        },
    },

    "boreal": {
        "name": "Proyecto Boreal",
        "description": (
            "Dominio de inventario y sincronización con WMS. "
            "Contiene almacenes, productos, existencias, movimientos "
            "e intentos de sincronización."
        ),

        "tables": {
            "public.warehouses": {
                "description": "Almacenes gestionados por Boreal.",
                "columns": {
                    "warehouse_code": "Código único del almacén.",
                    "warehouse_name": "Nombre del almacén.",
                    "city": "Ciudad donde se ubica.",
                    "active": "Indica si el almacén está activo.",
                },
            },

            "public.products": {
                "description": "Productos gestionados en inventario.",
                "columns": {
                    "sku": "Código SKU único del producto.",
                    "product_name": "Nombre del producto.",
                    "category": "Categoría del producto.",
                    "active": "Indica si el producto está activo.",
                },
                "categorical_values": {
                    "category": [
                        "Electrónica",
                        "Hogar",
                        "Oficina",
                    ],
                },
            },

            "public.inventory": {
                "description": (
                    "Existencia actual de un producto "
                    "en un almacén."
                ),
                "columns": {
                    "warehouse_id": "Almacén asociado.",
                    "product_id": "Producto asociado.",
                    "quantity": (
                        "Cantidad actualmente disponible."
                    ),
                    "updated_at": (
                        "Última actualización del inventario."
                    ),
                },
            },

            "public.movements": {
                "description": (
                    "Movimientos operacionales de inventario."
                ),
                "columns": {
                    "movement_number": (
                        "Número único del movimiento."
                    ),
                    "warehouse_id": "Almacén asociado.",
                    "product_id": "Producto asociado.",
                    "movement_type": (
                        "Tipo de movimiento de inventario."
                    ),
                    "quantity": "Cantidad involucrada.",
                    "status": (
                        "Estado operacional del movimiento."
                    ),
                    "created_at": "Fecha y hora de creación.",
                    "updated_at": (
                        "Fecha y hora de última actualización."
                    ),
                },
                "categorical_values": {
                    "movement_type": [
                        "ENTRY",
                        "EXIT",
                        "TRANSFER",
                    ],
                    "status": [
                        "PROCESSED",
                        "ERROR",
                        "PENDING",
                    ],
                },
            },

            "public.movement_attempts": {
                "description": (
                    "Intentos de procesamiento o sincronización "
                    "de los movimientos con el WMS."
                ),
                "columns": {
                    "movement_id": "Movimiento asociado.",
                    "attempt_number": (
                        "Número secuencial del intento."
                    ),
                    "result": "Resultado del intento.",
                    "error_code": (
                        "Código del error, cuando corresponde."
                    ),
                    "error_message": (
                        "Descripción del error, cuando corresponde."
                    ),
                    "attempted_at": (
                        "Fecha y hora del intento."
                    ),
                },
                "categorical_values": {
                    "result": [
                        "SUCCESS",
                        "ERROR",
                    ],
                },
            },
        },
    },

    "cobalto": {
        "name": "Proyecto Cobalto",
        "description": (
            "Dominio de soporte y atención de solicitudes. "
            "Contiene clientes, agentes, casos, eventos "
            "y reaperturas."
        ),

        "tables": {
            "support.customers": {
                "description": (
                    "Clientes que generan solicitudes de soporte."
                ),
                "columns": {
                    "customer_code": "Código único del cliente.",
                    "customer_name": "Nombre del cliente.",
                    "email": "Correo electrónico del cliente.",
                    "active": "Indica si el cliente está activo.",
                },
            },

            "support.agents": {
                "description": (
                    "Agentes responsables de atender casos."
                ),
                "columns": {
                    "agent_code": "Código único del agente.",
                    "agent_name": "Nombre del agente.",
                    "team": "Equipo al que pertenece.",
                    "active": "Indica si el agente está activo.",
                },
                "categorical_values": {
                    "team": [
                        "Nivel 1",
                        "Nivel 2",
                        "Especialistas",
                    ],
                },
            },

            "support.cases": {
                "description": (
                    "Casos o solicitudes de soporte de clientes."
                ),
                "columns": {
                    "case_number": "Número único del caso.",
                    "customer_id": "Cliente asociado.",
                    "assigned_agent_id": (
                        "Agente actualmente asignado."
                    ),
                    "title": "Título de la solicitud.",
                    "priority": "Prioridad del caso.",
                    "status": (
                        "Estado actual del caso. "
                        "OPEN: registrado y pendiente de iniciar atención. "
                        "IN_PROGRESS: atención iniciada; corresponde a 'en curso' "
                        "o 'en atención'. "
                        "CLOSED: caso cerrado. "
                        "'Casos abiertos' incluye OPEN e IN_PROGRESS. "
                        "'Casos en curso' incluye únicamente IN_PROGRESS."
                    ),
                    "created_at": (
                        "Fecha y hora de creación del caso. "
                        "Inicio del tiempo transcurrido para evaluar "
                        "el SLA según la documentación del proyecto."
                    ),
                    "updated_at": (
                        "Fecha y hora de última actualización del caso. "
                        "Registra modificaciones; no representa el cierre "
                        "ni el momento actual y no debe utilizarse como "
                        "fin del intervalo para calcular el SLA."
                    ),
                    "closed_at": (
                        "Fecha y hora de cierre del caso. Para casos "
                        "CLOSED permite calcular el tiempo desde su "
                        "creación hasta el cierre. Para casos abiertos, "
                        "el SLA se evalúa hasta la fecha y hora actual, "
                        "según la documentación del proyecto."
                    ),
                },
                "categorical_values": {
                    "priority": [
                        "CRITICAL",
                        "HIGH",
                        "MEDIUM",
                        "LOW",
                    ],
                    "status": [
                        "OPEN",
                        "IN_PROGRESS",
                        "CLOSED",
                    ],
                },
            },

            "support.case_events": {
                "description": (
                    "Historial de eventos registrados sobre un caso."
                ),
                "columns": {
                    "case_id": "Caso asociado.",
                    "event_type": "Tipo de evento.",
                    "description": "Descripción del evento.",
                    "event_at": (
                        "Fecha y hora en que ocurrió."
                    ),
                },
                "categorical_values": {
                    "event_type": [
                        "CREATED",
                        "ASSIGNED",
                        "COMMENT",
                    ],
                },
            },

            "support.case_reopenings": {
                "description": (
                    "Reaperturas registradas sobre casos "
                    "previamente atendidos."
                ),
                "columns": {
                    "case_id": "Caso reabierto.",
                    "reason": "Motivo de reapertura.",
                    "reopened_at": (
                        "Fecha y hora de reapertura."
                    ),
                    "resolved_at": (
                        "Fecha y hora de resolución posterior."
                    ),
                },
            },
        },
    },
}