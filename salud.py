"""Coverage and integrity report. A prepared text is not a published post."""
import argparse
import datetime as dt
import os
import re
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

from almacenamiento import StoreError
from reserva_evangelios import STORE, load, verified, save, source_family
from preparar_publicaciones import POSTS, BIBLE, chapter, validate_post
from referencias_biblicas import BOOKS
from versificacion import TORRES_LAST


def _ranges(keys):
    result = []
    for key in sorted(keys):
        day = dt.date.fromisoformat(key)
        if result and dt.date.fromisoformat(result[-1]['end']) + dt.timedelta(days=1) == day:
            result[-1]['end'] = key
            result[-1]['days'] += 1
        else:
            result.append({'start': key, 'end': key, 'days': 1})
    return result


def _consecutive(start, ready, horizon):
    for count in range(horizon):
        if (start + dt.timedelta(days=count)).isoformat() not in ready:
            return count
    return horizon


def _load_reported(path, errors):
    try:
        return load(path)
    except (StoreError, OSError) as exc:
        errors.append({'file': Path(path).name, 'error': type(exc).__name__})
        return {}


def _timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        stamp = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        return stamp.astimezone(dt.timezone.utc) if stamp.tzinfo else None
    except ValueError:
        return None


def audit(start, horizon=365, *, refs_path=STORE, posts_path=POSTS,
          cache=BIBLE, now=None):
    if not 1 <= horizon <= 366:
        raise ValueError('Horizonte inválido')
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        raise ValueError('El instante de auditoría debe incluir zona horaria')
    errors = []
    refs = _load_reported(refs_path, errors)
    posts = _load_reported(posts_path, errors)
    good_refs, good_posts = set(), set()
    missing, missing_refs, invalid_posts = [], [], []
    sources, families, translations = Counter(), Counter(), Counter()
    stale_checks, unknown_checks = [], []
    for offset in range(horizon):
        day = start + dt.timedelta(days=offset)
        key = day.isoformat()
        reference = refs.get(key, {})
        post = posts.get(key, {})
        if verified(reference, day):
            good_refs.add(key)
            sources.update(reference['sources'].keys())
            families.update({source_family(value) for value in reference['sources'].values()})
            if offset < min(7, horizon):
                stamp = _timestamp(reference.get('last_checked_at'))
                if stamp is None:
                    unknown_checks.append(key)
                elif stamp > now + dt.timedelta(minutes=5) or now - stamp > dt.timedelta(hours=36):
                    stale_checks.append(key)
        else:
            missing_refs.append(key)
        if key in good_refs and validate_post(day, reference, post, cache=cache, offline=True):
            good_posts.add(key)
            translations[post['translation']] += 1
        else:
            missing.append(key)
            if key in good_refs and key in posts:
                invalid_posts.append(key)

    # Count usable chapter files, not filenames; a corrupt chapter is not an
    # offline reserve. Validation does not initiate network access.
    chapters, invalid_chapters = 0, []
    for path in sorted(Path(cache).glob('*.json')):
        match = re.fullmatch(r'(MAT|MRK|LUK|JHN)-(\d+)\.json', path.name)
        if not match:
            invalid_chapters.append(path.name)
            continue
        try:
            verses=chapter(match[1], int(match[2]), Path(cache), offline=True)
            short=next(book for book,api in BOOKS.items() if api==match[1])
            last=TORRES_LAST[short][int(match[2])-1]
            if sorted(verses)!=list(range(1,last+1)):
                raise ValueError('Capítulo incompleto')
            chapters += 1
        except (ValueError, KeyError, TypeError, OSError):
            invalid_chapters.append(path.name)

    consecutive = _consecutive(start, good_posts, horizon)
    health = ('critical' if errors or consecutive < min(7, horizon) else
              'building' if consecutive < horizon else 'ready')
    return {
        'schema_version': 2,
        'date': start.isoformat(),
        'generated_at': now.astimezone(dt.timezone.utc).isoformat(),
        'timezone': 'Europe/Madrid',
        'horizon': horizon,
        'scope': 'verified_references_and_literal_texts',
        'references_verified': len(good_refs),
        'texts_ready': len(good_posts),
        # Compatibility field for existing dashboards; it counts text records,
        # not uploaded images, scheduled posts or successful delivery.
        'posts_ready': len(good_posts),
        'consecutive_days_ready': consecutive,
        'consecutive_reference_days': _consecutive(start, good_refs, horizon),
        'ready_ranges': _ranges(good_posts),
        'missing': missing,
        'missing_ranges': _ranges(missing),
        'missing_next_7': [key for key in missing if key < (start + dt.timedelta(days=7)).isoformat()],
        'missing_references': missing_refs,
        'invalid_prepared_texts': invalid_posts,
        'sources': dict(sources),
        'source_families': dict(families),
        'translations': dict(translations),
        'offline_chapters': chapters,
        'expected_offline_chapters':89,
        'complete_bible_cache':chapters==89 and not invalid_chapters,
        'invalid_chapters': invalid_chapters,
        'storage_errors': errors,
        'near_term_refresh': {
            'stale_or_future_timestamp': stale_checks,
            'unknown_timestamp': unknown_checks,
            'max_age_hours': 36,
        },
        'health': health,
        'published': False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--start', type=dt.date.fromisoformat,
                        default=dt.datetime.now(ZoneInfo('Europe/Madrid')).date())
    parser.add_argument('--horizon', type=int, default=365)
    parser.add_argument('--output', type=Path, default=Path(__file__).parent / 'reserva/estado.json')
    args = parser.parse_args()
    if not 1 <= args.horizon <= 366:
        parser.error('Horizonte inválido')
    report = audit(args.start, args.horizon)
    save(report, args.output)
    message = (
        '## Cobertura comprobada del Evangelio\n\n'
        f"- Referencias verificadas: **{report['references_verified']}/{report['horizon']}**\n"
        f"- Textos literales íntegros: **{report['texts_ready']}/{report['horizon']}**\n"
        f"- Días consecutivos con texto preparado: **{report['consecutive_days_ready']}**\n"
        f"- Capítulos bíblicos locales válidos: **{report['offline_chapters']}**\n"
        f"- Estado de la reserva textual: **{report['health']}**\n\n"
        'La comprobación de planes e imágenes se realiza en la simulación. '
        'Este informe no acredita ninguna publicación en redes.\n\n'
    )
    if report['missing']:
        message += 'Primeras fechas pendientes: ' + ', '.join(report['missing'][:14]) + '\n'
    if report['invalid_prepared_texts']:
        message += f"Textos que necesitan regeneración: {len(report['invalid_prepared_texts'])}.\n"
    if report['storage_errors']:
        message += 'Hay almacenes ilegibles; revisar el informe de integridad.\n'
    print(message)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
            stream.write(message)
    if report['health'] == 'critical':
        raise SystemExit('Cobertura crítica o almacén ilegible')


if __name__ == '__main__':
    main()
