"""Conservar los 89 capítulos de los Evangelios CC0 y auditar su identidad.

La cobertura de la edición histórica no equivale por sí sola a la cobertura del
leccionario: las citas litúrgicas necesitan concordancia de versificación.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path

from almacenamiento import write_json, read_json, backup_path
from preparar_publicaciones import API, BIBLE, COUNTS, BOOKS, chapter, validate_chapter
from versificacion import TORRES_LAST

EXPECTED_CHAPTERS = tuple((book, number) for book, total in COUNTS.items()
                          for number in range(1, total + 1))
EDITION_URL = 'https://emendatio.reverdin.eu/es/bibles/es-torres-amat-1884/'


def prefetch(cache=BIBLE, *, offline=False, workers=2):
    if isinstance(workers, bool) or not isinstance(workers, int) or not 1 <= workers <= 4:
        raise ValueError('Usar entre uno y cuatro trabajadores')
    cache = Path(cache)

    def inspect(pair):
        book, number = pair
        name = f'{book}-{number}.json'
        try:
            verses = chapter(book, number, cache, offline=offline)
            short_book = next(short for short, api_book in BOOKS.items() if api_book == book)
            expected_last = TORRES_LAST[short_book][number - 1]
            if sorted(verses) != list(range(1, expected_last + 1)):
                raise ValueError('Capítulo incompleto o numeración distinta de la edición verificada')
            path = cache / name
            if not offline and not backup_path(path).exists():
                # Upgrade chapters cached before durable storage was introduced.
                write_json(read_json(path),path,
                           validator=lambda data:validate_chapter(data,book,number)==verses)
            canonical = json.dumps(verses, ensure_ascii=False, sort_keys=True,
                                   separators=(',', ':')).encode('utf-8')
            record = {'book': book, 'chapter': number, 'verses': len(verses),
                      'first_verse': min(verses), 'last_verse': max(verses),
                      'contiguous_numbering': sorted(verses) == list(range(1, max(verses) + 1)),
                      'licence': 'CC0-1.0', 'source_url': f'{API}{book}/{number}.json',
                      'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                      'verses_sha256': hashlib.sha256(canonical).hexdigest()}
            return name, record, None
        except Exception as error:
            return name, None, f'{type(error).__name__}: {error}'

    records, failures = {}, {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for name, record, error in pool.map(inspect, EXPECTED_CHAPTERS):
            if error:
                failures[name] = error
            else:
                records[name] = record
    expected_names = {f'{book}-{number}.json' for book, number in EXPECTED_CHAPTERS}
    extras = sorted(path.name for path in cache.glob('*.json') if path.name not in expected_names)
    books = {}
    for book in dict.fromkeys(book for book, _ in EXPECTED_CHAPTERS):
        books[book] = {'expected': sum(b == book for b, _ in EXPECTED_CHAPTERS),
                       'valid': sum(record['book'] == book for record in records.values())}
    return {'schema_version': 1, 'edition': 'es-torres-amat-1884',
            'edition_url': EDITION_URL, 'versification': 'vulgate', 'licence': 'CC0-1.0',
            'expected_chapters': len(EXPECTED_CHAPTERS), 'valid_chapters': len(records),
            'complete_edition_cache': not failures, 'books': books,
            'chapters': dict(sorted(records.items())), 'failures': dict(sorted(failures.items())),
            'ignored_extra_files': extras}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=BIBLE)
    parser.add_argument('--offline', action='store_true', help='Auditar sin llamadas a Internet')
    parser.add_argument('--workers', type=int, choices=range(1, 5), default=2)
    parser.add_argument('--report', type=Path, help='Guardar el manifiesto opcional de capítulos y huellas')
    parser.add_argument('--json', action='store_true', help='Imprimir el informe completo')
    args = parser.parse_args()
    report = prefetch(args.cache, offline=args.offline, workers=args.workers)
    if args.report:
        write_json(report, args.report)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Capítulos de la edición CC0: {report['valid_chapters']}/{report['expected_chapters']}")
        for book, count in report['books'].items():
            print(f"  {book}: {count['valid']}/{count['expected']}")
        for name, reason in report['failures'].items():
            print('PENDIENTE', name, reason)
    if not report['complete_edition_cache']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
