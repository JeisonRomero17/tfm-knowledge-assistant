"""Regresión acumulada: truncado, completitud indeterminada y filas enumeradas.

Distingue en la síntesis:
- resultado truncado: existen más filas o elementos; el total puede desconocerse;
- completitud indeterminada: no puede confirmarse si existen más;
- filas recuperadas por la herramienta frente a elementos enumerados en la respuesta.

Simulado: cursor de PostgreSQL, lectura del tablero Monday y respuestas del LLM.
Real: execute_read_only_sql, result_size, evidencia y prompt de síntesis, aviso
determinista. La redacción final del LLM no se puede verificar aquí.
"""
from verificar_valores_semanticos import *

# Opción A: el backend redacta los hechos de recuperación; el modelo no los afirma.
BACKEND_FACTS_RULE = "Los hechos de recuperación de Monday y PostgreSQL, y su efecto en la"
NO_REPEAT_RULE = "repitas ni los interpretes en answer."
ENUMERATION_RULE = "No digas que listas, muestras o enumeras N elementos"


def synthesized(step_results, used):
    service = synthesis_service(used=used)
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        service.synthesize(question='Pregunta', step_results=step_results)
    call = synthesis_call(service)
    return call, summaries(call['input'].split('EVIDENCIA RECUPERADA POR EL SISTEMA:', 1)[1]
                           .split('Genera una respuesta final', 1)[0]), output.getvalue()


class TruncatedSynthesisTests(unittest.TestCase):
    def test_truncated_result_means_more_rows_exist_with_unknown_total(self):
        cursors = []
        result = run_sql([(i,) for i in range(1, 102)], max_rows=100, cursors=cursors)
        # El ejecutor comprobó una fila más del límite: hay más filas.
        self.assertEqual((result['returned_row_count'], result['total_row_count'], result['truncated']),
                         (100, None, True))
        self.assertNotIn('count(', ' '.join(cursors[0].statements).lower())
        call, found, _ = synthesized({'step_1': step('step_1', 'sql_query', result)}, ['step_1_sql'])
        summary = found['step_1']
        self.assertEqual((summary['returned_count'], summary['total_count'], summary['total_known'],
                          summary['truncated'], summary['metadata_consistent']), (100, None, False, True, True))
        for rule in (BACKEND_FACTS_RULE, NO_REPEAT_RULE):
            self.assertIn(rule, call['instructions'])
        notice = append_scope('Respuesta.', {'step_1': step('step_1', 'sql_query', result, domain='demo')})
        # El hecho lo redacta el backend, al principio y una sola vez.
        self.assertTrue(notice.startswith('**Resultados limitados o no confirmados**'))
        self.assertEqual(notice.count('Resultados limitados'), 1)
        self.assertIn('la herramienta recuperó solo las primeras 100 filas del resultado; el total no se calculó',
                      notice)
        self.assertNotIn('no se pudo confirmar', notice)

    def test_exactly_the_limit_is_complete_not_truncated(self):
        result = run_sql([(i,) for i in range(1, 101)], max_rows=100)
        size = result_size('sql_query', result)
        self.assertEqual((size['returned_count'], size['total_count'], size['truncated']), (100, 100, False))
        self.assertNotIn('Resultados limitados', append_scope('Respuesta.', {
            'step_1': step('step_1', 'sql_query', result)}))

    def test_truncated_with_known_total_reports_both_counts(self):
        result = monday_text_result(total=12, top_k=5)
        _, found, _ = synthesized({'step_1': step('step_1', 'monday_search', result)},
                                  ['step_1_monday_1'])
        self.assertEqual((found['step_1']['returned_count'], found['step_1']['total_count'],
                          found['step_1']['truncated']), (5, 12, True))


class IndeterminateCompletenessTests(unittest.TestCase):
    def test_indeterminate_result_neither_complete_nor_known_to_have_more(self):
        step_results = {'step_1': step('step_1', 'monday_search', {'items': monday_items(3)})}
        call, found, _ = synthesized(step_results, ['step_1_monday_1'])
        self.assertIsNone(found['step_1']['truncated'])
        self.assertIn(BACKEND_FACTS_RULE, call['instructions'])
        notice = append_scope('Respuesta.', step_results)
        self.assertIn('no se pudo confirmar que el resultado esté completo', notice)
        self.assertNotIn('solo las primeras', notice)

    def test_truncated_and_indeterminate_facts_are_distinct_backend_texts(self):
        # La distinción ya no depende del modelo: la redacta el backend.
        truncated = append_scope('Respuesta.', {'s': step('s', 'sql_query', run_sql(
            [(i,) for i in range(1, 102)], max_rows=100))})
        indeterminate = append_scope('Respuesta.', {'s': step('s', 'monday_search', {'items': monday_items(3)})})
        self.assertIn('solo las primeras 100 filas del resultado; el total no se calculó', truncated)
        self.assertNotIn('no se pudo confirmar', truncated)
        self.assertIn('no se pudo confirmar que el resultado esté completo', indeterminate)
        self.assertNotIn('solo las primeras', indeterminate)
        # El prompt ya no pide al modelo redactar ninguno de los dos.
        for removed in ('presenta el listado como parcial', 'indica que no pudo\n  confirmarse',
                        'Atribuye esa cifra a la recuperación'):
            self.assertNotIn(removed, SYNTHESIS_SYSTEM_PROMPT)


class RetrievedVersusEnumeratedTests(unittest.TestCase):
    def test_retrieved_rows_are_not_presented_as_enumerated_items(self):
        result = run_sql([(i,) for i in range(1, 102)], max_rows=100)
        call, found, _ = synthesized({'step_1': step('step_1', 'sql_query', result)}, ['step_1_sql'])
        self.assertEqual(found['step_1']['returned_count'], 100)
        self.assertIn(ENUMERATION_RULE, call['instructions'])
        self.assertIn('un rango o un resumen no es una\n  enumeración', call['instructions'])
        # El aviso del backend describe lo recuperado, no lo enumerado.
        notice = append_scope('Respuesta.', {'step_1': step('step_1', 'sql_query', result)})
        self.assertIn('la herramienta recuperó', notice)
        self.assertNotIn('se listaron', notice)

    def test_rules_are_general(self):
        block = SYNTHESIS_SYSTEM_PROMPT.split('TAMAÑO DE LOS RESULTADOS:', 1)[1].split('IDIOMA Y REVISIÓN', 1)[0]
        for specific in ('Boreal', 'Atlas', 'intentos', 'movimiento', '101', '100'):
            self.assertNotIn(specific, block)


if __name__ == '__main__':
    unittest.main(verbosity=2)
