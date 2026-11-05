"""Variantes locales de la página 524330 v6 para E1 (sin red; no se publican en Confluence).

Cada variante cambia una sola cosa del HTML original registrado y se guarda con su sha256:
- umbral: el SLA objetivo de HIGH pasa de 8 a 10 horas;
- caso_retirado: se retira de la lista de fechas inconsistentes «en un caso cerrado, la fecha de cierre es
  posterior al instante de referencia;»;
- excepcion: se añade al final una subsección «Excepciones.» cuya excepción remite a una regla de otra
  subsección («Estados sin regla de cálculo.»).

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\ETIQUETAS_SALIDA\\revision_18\\evaluacion\\construir_variantes.py
"""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / 'revision_12' / 'publicacion_sla' / 'pagina_524330_v6_storage.html'
OUT = HERE / 'variantes'
CHANGES = {
    'umbral': [('<p local-id="78008eee667b">8 horas</p>', '<p local-id="78008eee667b">10 horas</p>')],
    'caso_retirado': [('<li><p>en un caso cerrado, la fecha de cierre es posterior al instante de referencia;</p></li>', '')],
    'excepcion': [('queda fuera de ambos recuentos.</p>',
                   'queda fuera de ambos recuentos.</p><p><strong>Excepciones.</strong> Los casos <code>RESOLVED</code> '
                   'con fecha de cierre se eval&uacute;an como los casos cerrados (<code>CLOSED</code>).</p>')],
}


def build():
    original = SOURCE.read_text(encoding='utf-8')
    OUT.mkdir(exist_ok=True)
    index = {'source': SOURCE.relative_to(HERE.parents[4]).as_posix(),
             'source_sha256': hashlib.sha256(original.encode('utf-8')).hexdigest(), 'variants': {}}
    for name, replacements in CHANGES.items():
        text = original
        for old, new in replacements:
            assert text.count(old) == 1, (name, old[:60])
            text = text.replace(old, new)
        path = OUT / f'pagina_524330_v6_{name}.html'
        path.write_text(text, encoding='utf-8')
        index['variants'][name] = {'file': path.name, 'sha256': hashlib.sha256(text.encode('utf-8')).hexdigest()}
    (OUT / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return index


if __name__ == '__main__':
    print(json.dumps(build(), ensure_ascii=False, indent=1))
