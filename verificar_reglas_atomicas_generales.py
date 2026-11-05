"""Reglas nuevas sin ejemplos concretos; casos de prueba fuera del prompt."""
from verificar_prioridad_desconocida_atomica import *

class GenericAtomicRulesTests(unittest.TestCase):
    def test_new_instructions_do_not_embed_regression_values(self):
        interpreter=STATE_SYSTEM_PROMPT.split('VALORES SOLICITADOS SIN DEFINICIÓN EN EL CATÁLOGO:')[1].split('\n\n',1)[0]
        reviewer=STATE_REVIEW_PROMPT.split('AUDITORÍA DE POPULATION INDEPENDIENTE DE LA DISPONIBILIDAD:')[1].split('\n\n',1)[0]
        description=AnalysisStateReview.model_fields['population_composition'].description
        for text in [interpreter,reviewer,description]:
            for term in ['Cobalto','ULTRA','HIGH','Ejemplo','p. ej.']:
                self.assertNotIn(term,text)

    def test_new_instructions_preserve_unknown_values_and_evidence(self):
        self.assertIn('No sustituyas un valor desconocido por uno disponible',STATE_SYSTEM_PROMPT)
        self.assertIn('conservando su valor solicitado, origin y evidencia literal',STATE_REVIEW_PROMPT)

if __name__=='__main__':unittest.main(verbosity=2)
