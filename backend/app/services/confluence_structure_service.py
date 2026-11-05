"""Estructura de una página de Confluence desde su HTML de almacenamiento (revisión 18).

Determinista y sin LLM. A diferencia de normalize_confluence_storage (que produce el texto plano de la
RAG y no cambia), conserva la estructura que la documentación expresa con HTML:

- encabezados h1-h6 y párrafos enteramente en negrita (títulos);
- párrafos con una etiqueta inicial en negrita terminada en '.' o ':' (encabezado en línea), que abre
  una subsección hasta la siguiente etiqueta, título o encabezado;
- listas ul/ol con sus elementos y el anidamiento; la frase introductoria de una lista es el párrafo
  inmediatamente anterior si termina en ':';
- filas de tabla con el encabezado de cada columna.

Cada bloque tiene un identificador estable por posición (b<n>, b<n>.i<k> para elementos de lista,
b<n>.r<k> para filas) y sus unidades (frases, con la segmentación de documentary_reference_service.units;
una celda por unidad en las tablas). El contexto de cada bloque se calcula del árbol: cadena de
encabezados, título, etiqueta, frase introductoria, elemento padre y encabezados de columna. No
interpreta el contenido ni conoce ningún dominio.
"""
import copy
import hashlib
import re

from bs4 import BeautifulSoup, NavigableString, Tag

from backend.app.services.documentary_reference_service import units as sentence_spans

HEADINGS = {f'h{level}': level for level in range(1, 7)}
LISTS = ('ul', 'ol')
BOLD = ('strong', 'b')
LABEL_END = ('.', ':')
_SPACES = re.compile(r'\s+')


def storage_sha256(storage):
    return hashlib.sha256((storage or '').encode('utf-8')).hexdigest()


def _clean(text):
    return _SPACES.sub(' ', text or '').strip()


def _own_text(tag):
    """Texto de un elemento sin sus listas anidadas (que son bloques propios)."""
    clone = copy.copy(tag)
    for nested in clone.find_all(LISTS):
        nested.decompose()
    return _clean(clone.get_text(''))


def _first_bold(tag):
    """Texto en negrita al comienzo del elemento, o None."""
    for child in tag.children:
        if isinstance(child, NavigableString):
            if child.strip():
                return None
            continue
        if isinstance(child, Tag) and child.name in BOLD:
            return _clean(child.get_text(''))
        return None
    return None


class _Builder:
    def __init__(self):
        self.blocks, self.counter = [], 0
        self.headings = {}  # nivel -> (block_id, text)
        self.title = None
        self.label = None
        self.previous = None  # último bloque de párrafo del contenedor actual

    def section_context(self):
        context = [{'role': 'heading', 'block': block_id, 'text': text}
                   for _, (block_id, text) in sorted(self.headings.items())]
        if self.title:
            context.append({'role': 'title', 'block': self.title[0], 'text': self.title[1]})
        if self.label:
            context.append({'role': 'label', 'block': self.label[0], 'text': self.label[1]})
        return context

    def add(self, block_id, kind, text, context, unit_texts=None, **extra):
        if unit_texts is None:
            unit_texts = [text[a:b] for a, b in sentence_spans(text)]
        block = {'id': block_id, 'kind': kind, 'text': text, 'context': context,
                 'units': [{'id': f'{block_id}.u{n}', 'text': value} for n, value in enumerate(unit_texts, start=1)],
                 **extra}
        self.blocks.append(block)
        return block

    def next_id(self):
        self.counter += 1
        return f'b{self.counter}'

    def walk(self, container):
        for node in container.children:
            if isinstance(node, NavigableString):
                if node.strip():
                    self.paragraph_text(_clean(str(node)))
                continue
            if not isinstance(node, Tag):
                continue
            name = node.name
            if name in HEADINGS:
                self.heading(node, HEADINGS[name])
            elif name == 'p':
                self.paragraph(node)
            elif name in LISTS:
                self.list(node, self.section_context(), parent=None)
            elif name == 'table':
                self.table(node)
            elif node.find(['p', 'table', *LISTS, *HEADINGS]):
                self.walk(node)
            else:
                text = _clean(node.get_text(''))
                if text:
                    self.paragraph_text(text)

    def heading(self, node, level):
        text = _clean(node.get_text(''))
        if not text:
            return
        block_id = self.next_id()
        self.headings = {k: v for k, v in self.headings.items() if k < level}
        self.title = self.label = None
        self.add(block_id, 'heading', text, self.section_context(), level=level)
        self.headings[level] = (block_id, text)
        self.previous = None

    def paragraph(self, node):
        text = _clean(node.get_text(''))
        if not text:
            return
        bold = _first_bold(node)
        if bold and bold == text:  # párrafo entero en negrita: título
            block_id = self.next_id()
            self.label = None
            self.title = None
            self.add(block_id, 'title', text, self.section_context())
            self.title = (block_id, text)
            self.previous = None
            return
        if bold and bold.endswith(LABEL_END) and len(text) > len(bold):
            block_id = self.next_id()
            self.label = None
            context = self.section_context()
            self.label = (block_id, bold)
            block = self.add(block_id, 'paragraph', text, context, label=bold)
            self.previous = block
            return
        self.paragraph_text(text)

    def paragraph_text(self, text):
        block = self.add(self.next_id(), 'paragraph', text, self.section_context())
        self.previous = block

    def list(self, node, context, parent):
        block_id = self.next_id() if parent is None else parent
        intro = self.previous if parent is None and self.previous and self.previous['text'].endswith(':') else None
        base = list(context)
        if intro:
            base.append({'role': 'list_intro', 'block': intro['id'], 'text': intro['text']})
        if parent is None:
            self.add(block_id, 'list', '', base, unit_texts=[], ordered=node.name == 'ol')
        for number, item in enumerate((child for child in node.children if isinstance(child, Tag) and child.name == 'li'),
                                      start=1):
            item_id = f'{block_id}.i{number}'
            text = _own_text(item)
            item_context = list(base)
            if text:
                self.add(item_id, 'item', text, item_context, list=block_id)
            for nested in item.find_all(LISTS, recursive=True):
                if nested.find_parent('li') is item:
                    self.list(nested, item_context + ([{'role': 'parent_item', 'block': item_id, 'text': text}]
                                                      if text else []), parent=item_id)
        if parent is None:
            self.previous = None

    def table(self, node):
        rows = node.find_all('tr')
        if not rows:
            return
        block_id = self.next_id()
        context = self.section_context()
        first = rows[0].find_all(['th', 'td'])
        has_header = bool(first) and all(cell.name == 'th' for cell in first)
        headers = [_clean(cell.get_text('')) for cell in first] if has_header else []
        self.add(block_id, 'table', '', context, unit_texts=[], headers=headers)
        for number, row in enumerate(rows[1:] if has_header else rows, start=1):
            cells = [_clean(cell.get_text('')) for cell in row.find_all(['th', 'td'])]
            if not any(cells):
                continue
            row_context = context + [{'role': 'column', 'block': block_id, 'text': header} for header in headers]
            self.add(f'{block_id}.r{number}', 'row', ' | '.join(cells), row_context, unit_texts=cells,
                     table=block_id, columns=headers[:len(cells)])
        self.previous = None


def structure_from_storage(storage, page_id, version, title=None):
    """Estructura determinista de la página (bloques, unidades y contexto)."""
    soup = BeautifulSoup(storage or '', 'html.parser')
    builder = _Builder()
    builder.walk(soup)
    return {'page_id': str(page_id), 'version': version, 'title': title, 'storage_sha256': storage_sha256(storage),
            'blocks': builder.blocks}


def unit_index(structure):
    """{unit_id: (bloque, unidad)} en orden del documento."""
    return {unit['id']: (block, unit) for block in structure['blocks'] for unit in block['units']}


def unit_order(structure):
    return [unit['id'] for block in structure['blocks'] for unit in block['units']]


def block_index(structure):
    return {block['id']: block for block in structure['blocks']}


def list_items(structure, list_id):
    """Elementos (y anidados) de una lista, en orden."""
    return [block for block in structure['blocks']
            if block['kind'] == 'item' and (block.get('list') == list_id or block['id'].startswith(list_id + '.'))]


def context_of(structure, unit_ids):
    """Contexto literal de un grupo de unidades: el del bloque de la primera unidad y, dentro de un párrafo
    con etiqueta, la etiqueta si no forma parte del grupo."""
    index = unit_index(structure)
    if not unit_ids:
        return []
    block, _ = index[unit_ids[0]]
    context = list(block['context'])
    if block.get('label') and block['units'] and block['units'][0]['id'] not in unit_ids:
        context.append({'role': 'label', 'block': block['id'], 'text': block['label']})
    return context
