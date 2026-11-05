"""Regresión acumulada: instalación de assistant_config.conversation_turns (E2).

SIMULADO: cursor y conexión falsos; no hay base de datos. Comprueba el
contraste del DDL con las lecturas y escrituras reales del servicio, la
compatibilidad de una tabla existente y que una tabla incompatible no se
modifica.

La comprobación con PostgreSQL real (creación inicial, segunda ejecución e
ida y vuelta del servicio en una base desechable) está en
docs/revisiones/CONVERSATION_TURNS/herramientas/probar_base_desechable.py y no
forma parte de esta cadena offline.
"""
from verificar_inyeccion_fallos import *
import re
from pathlib import Path
from scripts import create_conversation_turns_table as installer

SERVICE_SOURCE = Path('backend/app/services/conversation_context_service.py').read_text(encoding='utf-8')


def ddl_columns():
    body = installer.CREATE_TABLE
    return {
        match.group(1): match.group(2)
        for match in re.finditer(r'(?m)^\s+([a-z_]+)\s+(BIGINT|TEXT|JSONB|TIMESTAMPTZ)\b(.*)$', body)
    }


def column(data_type, nullable=False, default=None, identity=False):
    return {'data_type': data_type, 'nullable': nullable, 'default': default, 'identity': identity}


def compatible_columns():
    return {
        'id': column('bigint', identity=True),
        'conversation_id': column('text'),
        'payload': column('jsonb'),
        'created_at': column('timestamp with time zone', default='now()'),
    }


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        text = ' '.join(sql.split())
        self.connection.executed.append(text)
        if 'FROM information_schema.tables' in text:
            self.result = [(self.connection.kind,)] if self.connection.kind else []
        elif 'FROM information_schema.columns' in text:
            self.result = [(name, c['data_type'], 'YES' if c['nullable'] else 'NO', c['default'],
                            'YES' if c['identity'] else 'NO')
                           for name, c in self.connection.columns.items()]
        elif 'FROM pg_indexes' in text:
            self.result = [(1,)] if self.connection.index else []
        else:
            self.result = []

    def fetchone(self):
        return self.result[0] if self.result else None

    def fetchall(self):
        return list(self.result)


class FakeConnection:
    def __init__(self, kind=None, columns=None, index=False):
        self.kind, self.columns, self.index = kind, columns or {}, index
        self.executed, self.commits, self.rollbacks = [], 0, 0

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def ddl(self):
        return [sql for sql in self.executed if sql.startswith(('CREATE', 'ALTER', 'DROP'))]


class ServiceContractTests(unittest.TestCase):
    """El DDL cubre exactamente lo que el servicio lee y escribe."""

    def test_service_uses_the_installed_table(self):
        self.assertEqual(set(re.findall(r'assistant_config\.(\w+)', SERVICE_SOURCE)), {installer.TABLE})
        self.assertEqual(installer.SCHEMA, 'assistant_config')

    def test_ddl_declares_every_column_the_service_reads_or_writes(self):
        select = re.search(r'SELECT\s+(.*?)\s+FROM', SERVICE_SOURCE, re.S).group(1)
        where = re.search(r'WHERE\s+(\w+)\s*=', SERVICE_SOURCE).group(1)
        order = re.search(r'ORDER BY\s+(\w+)', SERVICE_SOURCE).group(1)
        inserted = re.search(r'conversation_turns \((.*?)\)', SERVICE_SOURCE, re.S).group(1)
        used = ({c.strip() for c in select.split(',')} | {where, order}
                | {c.strip() for c in inserted.split(',')})
        self.assertEqual(used, {'created_at', 'payload', 'conversation_id', 'id'})
        self.assertEqual(set(ddl_columns()), used)

    def test_columns_omitted_by_the_insert_have_defaults(self):
        inserted = {c.strip() for c in re.search(
            r'conversation_turns \((.*?)\)', SERVICE_SOURCE, re.S).group(1).split(',')}
        self.assertEqual(inserted, {'conversation_id', 'payload'})
        self.assertRegex(installer.CREATE_TABLE, r'id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY')
        self.assertRegex(installer.CREATE_TABLE, r'created_at TIMESTAMPTZ NOT NULL DEFAULT NOW\(\)')

    def test_types_match_the_service_usage(self):
        columns = ddl_columns()
        self.assertEqual(columns['payload'], 'JSONB')          # Jsonb(payload) y row[1] como dict
        self.assertEqual(columns['created_at'], 'TIMESTAMPTZ')  # row[0].isoformat()
        self.assertIn('Jsonb(payload)', SERVICE_SOURCE)
        self.assertIn('row[0].isoformat()', SERVICE_SOURCE)

    def test_read_index_matches_the_query(self):
        self.assertIn('LIMIT 4', SERVICE_SOURCE)
        self.assertRegex(' '.join(installer.CREATE_INDEX.split()),
                         r'CREATE INDEX IF NOT EXISTS \w+ ON assistant_config\.conversation_turns '
                         r'\(conversation_id, id DESC\);')

    def test_every_statement_is_idempotent(self):
        for statement in (installer.CREATE_SCHEMA, installer.CREATE_TABLE, installer.CREATE_INDEX):
            self.assertIn('IF NOT EXISTS', statement)
        source = Path('scripts/create_conversation_turns_table.py').read_text(encoding='utf-8')
        # El instalador no contiene ninguna sentencia destructiva o de cambio.
        self.assertNotRegex(source, r'(?i)\b(DROP|TRUNCATE|DELETE|UPDATE|ALTER)\b')


class CompatibilityTests(unittest.TestCase):

    def test_compatible_table_has_no_problems(self):
        self.assertEqual(installer.compatibility_problems('BASE TABLE', compatible_columns()), [])
        relaxed = compatible_columns()
        relaxed['id'] = column('integer', default="nextval('turns_id_seq'::regclass)")
        relaxed['created_at'] = column('timestamp without time zone', nullable=True, default='now()')
        relaxed['extra'] = column('text', nullable=True)
        self.assertEqual(installer.compatibility_problems('BASE TABLE', relaxed), [])

    def test_incompatible_structures_are_reported(self):
        cases = {
            'view': ('VIEW', compatible_columns(), 'no es una tabla'),
            'missing': ('BASE TABLE', {k: v for k, v in compatible_columns().items() if k != 'payload'},
                        'Falta la columna payload'),
            'json': ('BASE TABLE', {**compatible_columns(), 'payload': column('json')}, 'payload es json'),
            'no_default': ('BASE TABLE', {**compatible_columns(), 'created_at': column('timestamp with time zone')},
                           'created_at no tiene valor por defecto'),
            'no_identity': ('BASE TABLE', {**compatible_columns(), 'id': column('bigint')},
                            'id no tiene valor por defecto'),
            'extra_required': ('BASE TABLE', {**compatible_columns(), 'owner': column('text')},
                               'adicional owner'),
        }
        for name, (kind, columns, expected) in cases.items():
            with self.subTest(name):
                problems = installer.compatibility_problems(kind, columns)
                self.assertTrue(any(expected in problem for problem in problems), problems)


class InstallerTransactionTests(unittest.TestCase):
    """Creación, segunda ejecución y tabla incompatible, con conexión falsa."""

    def test_missing_table_is_created_with_schema_and_index(self):
        connection = FakeConnection()
        report = installer.ensure_conversation_turns_table(connection)
        self.assertEqual(report['status'], 'created')
        self.assertEqual(len(connection.ddl()), 3)
        self.assertEqual((connection.commits, connection.rollbacks), (1, 0))

    def test_second_run_on_compatible_table_changes_nothing(self):
        connection = FakeConnection('BASE TABLE', compatible_columns(), index=True)
        report = installer.ensure_conversation_turns_table(connection)
        self.assertEqual((report['status'], report['actions']), ('verified', []))
        self.assertEqual(connection.ddl(), [])

    def test_compatible_table_without_index_only_gets_the_index(self):
        connection = FakeConnection('BASE TABLE', compatible_columns(), index=False)
        report = installer.ensure_conversation_turns_table(connection)
        self.assertEqual(report['status'], 'verified')
        self.assertEqual(len(connection.ddl()), 1)
        self.assertTrue(connection.ddl()[0].startswith('CREATE INDEX IF NOT EXISTS'))

    def test_incompatible_table_is_reported_without_any_ddl(self):
        connection = FakeConnection('BASE TABLE', {**compatible_columns(), 'payload': column('text')})
        report = installer.ensure_conversation_turns_table(connection)
        self.assertEqual(report['status'], 'incompatible')
        self.assertTrue(report['problems'])
        self.assertEqual(connection.ddl(), [])
        self.assertEqual((connection.commits, connection.rollbacks), (0, 1))

    def test_main_exits_with_error_on_incompatible_table(self):
        connection = FakeConnection('VIEW', compatible_columns())
        connection.close = Mock()
        output = io.StringIO()
        with patch('backend.app.repositories.vector_repository.get_connection', Mock(return_value=connection)), \
             contextlib.redirect_stdout(output):
            code = installer.main()
        self.assertEqual(code, 2)
        self.assertIn('No se modificó nada', output.getvalue())
        connection.close.assert_called_once()


if __name__ == '__main__':
    unittest.main(verbosity=2)
