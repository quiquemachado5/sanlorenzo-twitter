"""Concordancia conservadora Torres Amat/Vulgata → numeración moderna.

Datos numéricos adaptados de STEP Bible/TVTMS (CC BY 4.0), CrossWire y cotejo
Torres Amat/Nova Vulgata. Véase docs/versificacion.md para fuentes, versión y
cambios. Nunca se cambia el texto ni se reconstruye un versículo parcial.
"""
from referencias_biblicas import Reference

MAPPING_VERSION = 1
SOURCE_SCHEME = 'torres-amat-1884-vulgate'
MODERN_LAST = {
    'Mt': (25,23,17,25,48,34,29,34,38,42,30,50,58,36,39,28,27,35,30,34,46,46,39,51,46,75,66,20),
    'Mc': (45,28,35,41,43,56,37,38,50,52,33,44,37,72,47,20),
    'Lc': (80,52,38,44,39,49,50,56,62,42,54,59,35,35,32,31,37,43,48,47,38,71,56,53),
    'Jn': (51,25,36,54,47,71,53,59,41,42,57,50,38,31,27,33,26,40,42,31,25),
}
TORRES_LAST = dict(MODERN_LAST)
TORRES_LAST['Mt'] = MODERN_LAST['Mt'][:16] + (26,) + MODERN_LAST['Mt'][17:]
TORRES_LAST['Mc'] = (45,28,35,40,43,56,37,39,49,52,33,44,37,72,47,20)
TORRES_LAST['Jn'] = (51,25,36,54,47,72,53,59,41,42,56,50,38,31,27,33,26,40,42,31,25)

# A source verse bordering these divisions is accepted only when both modern
# verses are wholly present in the selected reading. This is intentionally more
# conservative than asserting an exact word-level division across translations.
_BOUNDARIES = {
    'Mt': ((2,2),(5,5),(9,24),(10,3),(15,6),(17,15),(20,5)),
    'Mc': ((3,20),(6,28),(12,15),(13,9),(16,8)),
    'Lc': ((1,74),(4,19),(6,18),(7,19),(9,43),(10,22),(14,4),(14,35),
           (16,23),(17,36),(19,42),(22,67),(24,46)),
    'Jn': ((1,39),(4,14),(4,36),(6,52),(7,1),(9,12),(11,35),(13,31)),
}
# Do not choose passages often absent in modern critical editions, even if a
# broad numeric interval includes their historical verse number. Other complete
# verses in the authorized reading remain available.
_AVOID = {
    'Mt': {(12,47),(17,21),(18,11),(21,44),(23,14)},
    'Mc': {(7,16),(9,44),(9,46),(11,26),(15,28)},
    'Lc': {(17,36),(23,17)},
    'Jn': {(5,3),(5,4)},
}


def _previous(book, chapter, verse):
    if verse > 1:
        return chapter, verse - 1
    return chapter - 1, MODERN_LAST[book][chapter - 2]


def source_to_lectionary(book, chapter, verse):
    """Return every modern verse overlapped by one complete historical verse."""
    if (book not in TORRES_LAST or not isinstance(chapter, int) or not isinstance(verse, int)
            or not 1 <= chapter <= len(TORRES_LAST[book])
            or not 1 <= verse <= TORRES_LAST[book][chapter - 1]):
        raise ValueError('Versículo fuera de la edición Torres Amat')
    if book == 'Mt' and chapter == 17:
        if verse == 14:
            return ((17,14),(17,15))
        if verse >= 15:
            return ((17,verse + 1),)
    if book == 'Mc':
        if chapter == 4 and verse == 40:
            return ((4,40),(4,41))
        if chapter == 8 and verse == 39:
            return ((9,1),)
        if chapter == 9:
            return ((9,verse + 1),)
    if book == 'Jn':
        if chapter == 6 and verse in (51,52):
            return ((6,51),)
        if chapter == 6 and verse >= 53:
            return ((6,verse - 1),)
        if chapter == 11 and verse == 56:
            return ((11,56),(11,57))
    return ((chapter,verse),)


def required_lectionary_verses(book, chapter, verse):
    targets = set(source_to_lectionary(book, chapter, verse))
    for next_chapter, next_verse in _BOUNDARIES[book]:
        pair = {(next_chapter,next_verse), _previous(book,next_chapter,next_verse)}
        if targets & pair:
            targets.update(pair)
    return tuple(sorted(targets))


def source_verse_allowed(reading: Reference, chapter, verse):
    try:
        targets = required_lectionary_verses(reading.book, chapter, verse)
        if set(targets) & _AVOID[reading.book]:
            return False
        return all(reading.contains_whole(c, v) for c, v in targets)
    except (ValueError, KeyError, TypeError):
        return False


def source_chapters_for(reading: Reference):
    chapters = set(reading.chapters)
    if reading.book == 'Mc' and 9 in chapters:
        chapters.add(8)  # Modern Mc 9,1 belongs to Vulgata/Torres Amat Mc 8,39.
    return tuple(sorted(chapters))
