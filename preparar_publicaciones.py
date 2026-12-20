"""Preparación autónoma de publicaciones. Sin redes sociales ni IA.

La edición histórica Torres Amat (1883-1884), transcripción Emendatio CC0,
se utiliza como respaldo textual y se identifica explícitamente.
La numeración litúrgica se verifica por separado; no se usan versículos parciales.
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo
from reserva_evangelios import load, verified, save
from referencias_biblicas import BOOKS, COUNTS, parse_reference, full_verse_candidates
from almacenamiento import read_json as read_store_json, replace_from_verified_source, backup_path
from versificacion import (MAPPING_VERSION, SOURCE_SCHEME, source_to_lectionary,
                           source_verse_allowed, source_chapters_for)

ROOT = Path(__file__).parent
BIBLE = ROOT / 'reserva' / 'biblia'
POSTS = ROOT / 'reserva' / 'publicaciones.json'
API = 'https://emendatio.reverdin.eu/api/v1/bibles/es-torres-amat-1884/'
CREDIT = 'Biblia Torres Amat, ed. 1883-1884 (Emendatio, CC0)'
LOCAL_CREDIT = 'Sevilla Siempre Adelante · Palabra Viva'
MAX_IMAGE_CREDIT = 'Parroquia de San Lorenzo Mártir'
GENERATOR_VERSION = 3


def weighted_length(text):
    """Conservative X length; this format contains no shortened links."""
    return sum(1 if ord(char) <= 0x10ff else 2 for char in text)


def credit_line(translation):
    if translation == CREDIT:
        return 'Biblia Torres Amat'
    if translation == LOCAL_CREDIT:
        return LOCAL_CREDIT
    raise ValueError('Procedencia no reconocida')


def local_quote(row):
    source = row.get('sources', {}).get('Sevilla', {})
    quote = source.get('quote')
    if source.get('reference') != row.get('reference') or not isinstance(quote, str):
        return None
    if not 20 <= len(quote) <= 110 or not 4 <= len(quote.split()) <= 20:
        return None
    if any(x in quote for x in ('http', '#', '<', '>', '\n', '\r', '\x00')):
        return None
    return quote


def read_json(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'SanLorenzoCalendar/1.0'})
    with urllib.request.urlopen(req, timeout=20) as response:
        if response.url != url:
            raise ValueError('Redirección inesperada en Biblia')
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError('Respuesta excesiva')
    return json.loads(raw)


def validate_chapter(data, book, num):
    if not isinstance(data, dict):
        raise ValueError('Capítulo no estructurado')
    if (data.get('work') != 'es-torres-amat-1884' or data.get('book') != book
            or str(data.get('chapter')) != str(num) or data.get('licence') != 'CC0-1.0'):
        raise ValueError('Identidad o licencia de capítulo no confirmada')
    records = data.get('verses')
    if not isinstance(records, list) or not 1 <= len(records) <= 176:
        raise ValueError('Lista de versículos inválida')
    verses = {}
    for record in records:
        if not isinstance(record, dict):
            raise ValueError('Versículo no estructurado')
        number, text = record.get('n'), record.get('text')
        if isinstance(number, bool) or not str(number).isdigit() or not 1 <= int(number) <= 176:
            raise ValueError('Número de versículo inválido')
        number = int(number)
        if number in verses:
            raise ValueError('Versículo duplicado')
        if not isinstance(text, str) or not text.strip() or len(text) > 20_000:
            raise ValueError('Texto de versículo inválido')
        if any(ord(char) < 32 and char not in '\n\r\t' for char in text):
            raise ValueError('Carácter de control en el texto')
        verses[number] = text
    return verses


def chapter(book, num, cache=BIBLE, offline=False):
    if book not in COUNTS or isinstance(num, bool) or not 1 <= num <= COUNTS[book]:
        raise ValueError('Capítulo inválido')
    path = Path(cache) / (book + '-' + str(num) + '.json')
    def schema(data):
        try:
            validate_chapter(data, book, num)
            return True
        except (ValueError, TypeError, KeyError):
            return False
    if path.exists() or backup_path(path).exists():
        try:
            return validate_chapter(read_store_json(path, schema), book, num)
        except (ValueError, TypeError, KeyError):
            if offline:
                raise ValueError('Capítulo local inválido: ' + path.name)
            # Repair only from a new response passing the same identity and license checks.
    elif offline:
        raise FileNotFoundError(path)
    data = read_json(API + book + '/' + str(num) + '.json')
    verses = validate_chapter(data, book, num)
    replace_from_verified_source(data, path, schema)
    return verses


def verse_candidates(ref):
    """Legacy single-chapter view, with conservative cross-chapter boundaries.

    quote_for uses every chapter in parse_reference instead of this compatibility
    helper. Partial boundary verses are deliberately excluded.
    """
    reference = parse_reference(ref)
    for num in reference.chapters:
        allowed = full_verse_candidates(ref, num)
        if allowed:
            return reference.api_book, num, allowed
    raise ValueError('No hay versículos completos')


def _base_text(day, ref, quote, translation):
    return (f'📖 EVANGELIO DEL DÍA | {day:%d/%m/%Y}\n\n«{quote}»\n\n{ref}\n\n'
            f'{credit_line(translation)}\n#EvangelioDelDía #PalabraViva')


def quote_budget(day, ref, translation=CREDIT):
    reserved = '\nImagen: ' + MAX_IMAGE_CREDIT
    return 280 - weighted_length(_base_text(day, ref, '', translation) + reserved)


def fit_quote(text, maximum):
    """Keep a literal quote or a contiguous prefix explicitly marked as an excerpt."""
    text = ' '.join(text.split())
    if weighted_length(text) <= maximum:
        return text
    words = text.split()
    for count in range(min(len(words) - 1, 20), 3, -1):
        excerpt = ' '.join(words[:count]).rstrip(',;:') + '…'
        if weighted_length(excerpt) <= maximum:
            return excerpt
    raise ValueError('La estructura no deja espacio para una cita legible')


def _literal_in_text(quote, text):
    if not isinstance(quote, str) or not 4 <= len(quote.split()) <= 22:
        return False
    if any(char in quote for char in '[]<>\n\r\x00'):
        return False
    normalized = ' '.join(text.split())
    if quote.endswith('…'):
        # A clipped quote may only be the original prefix, not a joined summary.
        prefix = quote[:-1]
        return bool(prefix) and normalized.lstrip('«»“”').startswith(prefix)
    return quote in normalized


def quote_for(ref, cache=BIBLE, offline=False, *, max_weight=112):
    reference = parse_reference(ref)
    candidates = []
    errors = []
    for num in source_chapters_for(reference):
        try:
            verses = chapter(reference.api_book, num, cache, offline)
        except (OSError, ValueError, TypeError) as error:
            errors.append(str(error))
            continue
        for number, original in sorted(verses.items()):
            if not source_verse_allowed(reference, num, number):
                continue
            text = ' '.join(original.split()).strip('«»“”')
            if not text or any(char in text for char in '[]<>'):
                continue
            # Prefer a whole verse or complete sentence. All candidates remain
            # contiguous, literal pieces of one authorized full verse.
            fragments = [(0, text)]
            fragments += [(1, match.strip().strip('«»“”'))
                          for match in re.findall(r'[^.!?]+[.!?]+(?:[»”])?', text)]
            fragments += [(2, match.strip().strip('«»“”'))
                          for match in re.findall(r'[^.!?;:]+[.!?;:]+(?:[»”])?', text)]
            for rank, fragment in fragments:
                if (4 <= len(fragment.split()) <= 22 and 18 <= len(fragment)
                        and weighted_length(fragment) <= max_weight):
                    # A trailing colon introduces words outside the selection;
                    # keep it only if no sentence or other clause fits.
                    rank += 2 if fragment.endswith(':') else 0
                    candidates.append((rank, fragment[:1].islower(),
                                       abs(len(fragment) - 80), num, number, fragment))
            try:
                excerpt = fit_quote(text, min(max_weight, 110))
                if excerpt != text and 4 <= len(excerpt.split()) <= 22 and len(excerpt) >= 18:
                    candidates.append((5, excerpt[:1].islower(),
                                       abs(len(excerpt) - 80), num, number, excerpt))
            except ValueError:
                pass
    if not candidates:
        detail = '; '.join(errors[:2]) if errors else 'sin versículos completos utilizables'
        raise ValueError('No hay fragmento textual verificable: ' + detail)
    _, _, _, num, number, text = min(candidates)
    return {'quote': text, 'verse': f'{reference.book} {num}, {number}', 'translation': CREDIT,
            'verse_scheme': SOURCE_SCHEME, 'mapping_version': MAPPING_VERSION,
            'lectionary_verses': [f'{reference.book} {c}, {v}'
                                 for c, v in source_to_lectionary(reference.book, num, number)]}


def stable_id(day):
    return 'evangelio-' + day.isoformat()


def format_post(day, ref, quote, translation=CREDIT):
    if not isinstance(quote, str) or not quote or any(char in quote for char in '\n\r\x00<>'):
        raise ValueError('Cita vacía o inválida')
    parse_reference(ref)
    text = _base_text(day, ref, quote, translation)
    if weighted_length(text + '\nImagen: ' + MAX_IMAGE_CREDIT) > 280:
        raise ValueError('Longitud excedida incluyendo crédito de imagen')
    return text


def publication_time(day, row=None):
    # A provider may explicitly identify the Easter Vigil; do not silently label
    # its Gospel as a morning Mass. Other daily devotional posts retain 08:00.
    hour = 21 if (row or {}).get('liturgical_context') == 'easter_vigil' else 8
    return dt.datetime.combine(day, dt.time(hour), ZoneInfo('Europe/Madrid')).isoformat()


def gospel_post(day, row, cache=BIBLE, offline=False):
    if not verified(row, day):
        raise ValueError('Referencia no contrastada')
    local = local_quote(row)
    if local:
        quote = fit_quote(local, quote_budget(day, row['reference'], LOCAL_CREDIT))
        selected = {'quote': quote, 'verse': None, 'translation': LOCAL_CREDIT}
    else:
        selected = quote_for(row['reference'], cache, offline,
                             max_weight=quote_budget(day, row['reference'], CREDIT))
    text = format_post(day, row['reference'], selected['quote'], selected['translation'])
    return {'id': stable_id(day), 'fecha': day.isoformat(), 'hora': publication_time(day, row),
            'texto': text, 'reference': row['reference'], 'quote': selected['quote'],
            'verse': selected['verse'], 'translation': selected['translation'],
            'verse_scheme': selected.get('verse_scheme'),
            'mapping_version': selected.get('mapping_version'),
            'lectionary_verses': selected.get('lectionary_verses', []),
            'liturgical_context': row.get('liturgical_context'),
            'liturgical_label': row.get('liturgical_label'),
            'sources': row['sources'], 'image_candidate': row.get('image'),
            'image_fallback': 'original-card', 'generator_version': GENERATOR_VERSION,
            'sha256': hashlib.sha256(text.encode()).hexdigest()}


def validate_post(day, row, post, cache=BIBLE, offline=True):
    """Check identity, exact source wording, allowed verses, template and hash.

    No network is used by default. A checksum alone cannot establish that the
    quote belongs to the validated day's reading.
    """
    try:
        if not isinstance(post, dict) or not verified(row, day):
            return False
        if (post.get('id') != stable_id(day) or post.get('fecha') != day.isoformat()
                or post.get('hora') != publication_time(day, row)
                or post.get('reference') != row.get('reference')):
            return False
        if post.get('sources') != row.get('sources'):
            return False
        if post.get('liturgical_context') != row.get('liturgical_context') or post.get('liturgical_label') != row.get('liturgical_label'):
            return False
        quote, ref, translation = post['quote'], post['reference'], post['translation']
        text = format_post(day, ref, quote, translation)
        if post.get('texto') != text or post.get('sha256') != hashlib.sha256(text.encode()).hexdigest():
            return False
        if translation == LOCAL_CREDIT:
            source_quote = local_quote(row)
            if not source_quote or post.get('verse') is not None:
                return False
            return quote == fit_quote(source_quote, quote_budget(day, ref, translation))
        if translation != CREDIT:
            return False
        reading = parse_reference(ref)
        verse = parse_reference(post['verse'])
        if verse.book != reading.book or len(verse.spans) != 1:
            return False
        span = verse.spans[0]
        if (span.start_chapter, span.start_verse) != (span.end_chapter, span.end_verse):
            return False
        if (span.start_suffix or span.end_suffix
                or not source_verse_allowed(reading, span.start_chapter, span.start_verse)):
            return False
        if post.get('verse_scheme') != SOURCE_SCHEME or post.get('mapping_version') != MAPPING_VERSION:
            return False
        mapped = [f'{reading.book} {c}, {v}' for c, v in source_to_lectionary(reading.book, span.start_chapter, span.start_verse)]
        if post.get('lectionary_verses') != mapped:
            return False
        verses = chapter(verse.api_book, span.start_chapter, cache, offline)
        return _literal_in_text(quote, verses.get(span.start_verse, ''))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def build(start, horizon, offline=False, store=POSTS, cache=BIBLE, *, refs_path=None):
    if not 1<=horizon<=366:
        raise ValueError('Horizonte inválido')
    refs = load() if refs_path is None else load(refs_path)
    existing = load(store)
    missing = []
    for offset in range(horizon):
        day = start + dt.timedelta(days=offset)
        key = day.isoformat()
        try:
            row = refs.get(key, {})
            if not verified(row, day):
                raise ValueError('Sin referencia confirmada')
            old = existing.get(key, {})
            # Refresh metadata before validation; this never changes quote or its
            # source chapter. Newly available primary wording upgrades the backup.
            candidate = dict(old, sources=row['sources'])
            candidate['image_candidate'] = row.get('image')
            candidate['liturgical_context'] = row.get('liturgical_context')
            candidate['liturgical_label'] = row.get('liturgical_label')
            target = LOCAL_CREDIT if local_quote(row) else CREDIT
            if candidate.get('translation') == target and validate_post(day, row, candidate, cache, offline=True):
                existing[key] = candidate
                continue
            existing[key] = gospel_post(day, row, cache, offline)
        except Exception as error:
            missing.append(key)
            print('PENDIENTE POST', key, str(error), flush=True)
    for key in missing:
        existing.pop(key, None)
    retained={}
    for key,value in existing.items():
        try:
            date=dt.date.fromisoformat(key)
            if date.isoformat()!=key: raise ValueError('Fecha no canónica')
        except (ValueError,TypeError):
            print('CLAVE DE PUBLICACIÓN OMITIDA: fecha no válida',flush=True)
            continue
        if start-dt.timedelta(days=30)<=date<start+dt.timedelta(days=366):
            retained[key]=value
    existing=retained
    save(existing, store)
    print('Publicaciones completas:', horizon - len(missing), '/', horizon)
    return existing, missing


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--start', type=dt.date.fromisoformat,
                        default=dt.datetime.now(ZoneInfo('Europe/Madrid')).date())
    parser.add_argument('--horizon', type=int, default=14)
    parser.add_argument('--offline', action='store_true')
    args = parser.parse_args()
    if not 1 <= args.horizon <= 366:
        parser.error('Horizonte inválido')
    _, missing = build(args.start, args.horizon, args.offline)
    if missing:
        raise SystemExit('Fechas sin publicación completa: ' + ', '.join(missing))


if __name__ == '__main__':
    main()
