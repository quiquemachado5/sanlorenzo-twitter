"""Parsear citas de los Evangelios sin confundir capítulos y versículos.

La gramática admite intervalos, segmentos discontinuos, capítulos separados por
punto y coma y límites parciales (a-f). Un límite parcial nunca autoriza citar el
versículo completo; no se intenta adivinar la división de una traducción.
"""
from dataclasses import dataclass
import re

BOOKS = {'Mt': 'MAT', 'Mc': 'MRK', 'Lc': 'LUK', 'Jn': 'JHN'}
COUNTS = {'MAT': 28, 'MRK': 16, 'LUK': 24, 'JHN': 21}
_ENDPOINT = r'(\d+)([a-f]*)'
_CROSS_PART = re.compile(_ENDPOINT + r'-(\d+),' + _ENDPOINT + r'(?=[.,]|$)')
_SIMPLE_PART = re.compile(_ENDPOINT + r'(?:-' + _ENDPOINT + r')?(?=[.,]|$)')


@dataclass(frozen=True)
class Span:
    start_chapter: int
    start_verse: int
    start_suffix: str
    end_chapter: int
    end_verse: int
    end_suffix: str

    def contains_whole(self, chapter, verse):
        position = (chapter, verse)
        if not (self.start_chapter, self.start_verse) <= position <= (self.end_chapter, self.end_verse):
            return False
        if position == (self.start_chapter, self.start_verse) and self.start_suffix:
            return False
        if position == (self.end_chapter, self.end_verse) and self.end_suffix:
            return False
        return True


@dataclass(frozen=True)
class Reference:
    book: str
    spans: tuple

    @property
    def api_book(self):
        return BOOKS[self.book]

    @property
    def chapters(self):
        return tuple(sorted({chapter for span in self.spans
                             for chapter in range(span.start_chapter, span.end_chapter + 1)}))

    def contains_whole(self, chapter, verse):
        return any(span.contains_whole(chapter, verse) for span in self.spans)

    @property
    def canonical(self):
        sections = []
        current_chapter = None
        for span in self.spans:
            part = str(span.start_verse) + span.start_suffix
            if (span.start_chapter, span.start_verse, span.start_suffix) != (span.end_chapter, span.end_verse, span.end_suffix):
                part += '-'
                if span.end_chapter != span.start_chapter:
                    part += str(span.end_chapter) + ','
                part += str(span.end_verse) + span.end_suffix
            if current_chapter is None:
                sections.append(f'{span.start_chapter}, {part}')
            elif current_chapter == span.start_chapter:
                sections.append('.' + part)
            else:
                sections.append(f'; {span.start_chapter}, {part}')
            current_chapter = span.end_chapter
        return self.book + ' ' + ''.join(sections)


def parse_reference(value):
    if not isinstance(value, str) or len(value) > 160:
        raise ValueError('Referencia bíblica inválida')
    value = value.strip().replace('–', '-').replace('—', '-')
    header = re.fullmatch(r'(Mt|Mc|Lc|Jn)\s+(.+)', value)
    if not header:
        raise ValueError('Libro o referencia no reconocidos: ' + value)
    book, citation = header.groups()
    citation = re.sub(r'\s+', '', citation)
    spans = []
    for section in citation.split(';'):
        match = re.fullmatch(r'(\d+),(.+)', section)
        if not match:
            raise ValueError('Capítulo no identificado: ' + section)
        current_chapter = int(match[1])
        segments = match[2]
        position = 0
        while position < len(segments):
            interval = _CROSS_PART.match(segments, position)
            if interval:
                start, start_suffix, end_chapter, end, end_suffix = interval.groups()
                end_chapter = int(end_chapter)
            else:
                interval = _SIMPLE_PART.match(segments, position)
                if not interval:
                    raise ValueError('Segmento bíblico ambiguo: ' + segments[position:])
                start, start_suffix, end, end_suffix = interval.groups()
                end_chapter = current_chapter
            start, end = int(start), int(end or start)
            end_suffix = end_suffix if end_suffix is not None else start_suffix
            if not 1 <= current_chapter <= COUNTS[BOOKS[book]] or not 1 <= end_chapter <= COUNTS[BOOKS[book]]:
                raise ValueError('Capítulo fuera del Evangelio')
            if not 1 <= start <= 176 or not 1 <= end <= 176:
                raise ValueError('Número de versículo inválido')
            if (end_chapter, end) < (current_chapter, start):
                raise ValueError('Intervalo invertido')
            for suffix in (start_suffix, end_suffix):
                if suffix != ''.join(sorted(set(suffix))):
                    raise ValueError('Límite parcial inválido')
            if (end_chapter, end) == (current_chapter, start) and start_suffix and end_suffix and start_suffix > end_suffix:
                raise ValueError('Intervalo parcial invertido')
            spans.append(Span(current_chapter, start, start_suffix, end_chapter, end, end_suffix))
            # A segment following a cross-chapter range belongs to its final chapter.
            current_chapter = end_chapter
            position = interval.end()
            if position < len(segments):
                position += 1
                if position == len(segments):
                    raise ValueError('Segmento final vacío')
    if not spans:
        raise ValueError('Referencia vacía')
    return Reference(book, tuple(spans))


def canonical_reference(value):
    return parse_reference(value).canonical


def full_verse_candidates(value, chapter):
    """Return possible full verses for one chapter; actual text supplies its end."""
    reference = parse_reference(value)
    return [verse for verse in range(1, 177) if reference.contains_whole(chapter, verse)]
