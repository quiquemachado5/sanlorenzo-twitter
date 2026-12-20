"""Preparar imágenes, plan y vista previa autónoma; jamás publicar en redes."""
import argparse
import base64
import datetime as dt
import hashlib
from html import escape
import io
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.parse
import warnings
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont, ImageOps

from almacenamiento import read_json as read_store_json
from calendario import fechas
from evangelio_referencias import open_checked
from reserva_evangelios import STORE, load
from preparar_publicaciones import POSTS, BIBLE, CREDIT, credit_line, validate_post, weighted_length

ROOT = Path(__file__).parent
IMAGE_CACHE = ROOT / 'reserva' / 'imagenes'
ALLOWED = 'www.archisevillasiempreadelante.org'
MAX_BYTES = 8_000_000
CACHE_MAX_BYTES = 32_000_000
MAX_PIXELS = 20_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS
FONTS = Path('/usr/share/fonts/truetype/dejavu')


def _atomic(path, raw):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.' + path.name,
                                         suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def font(name, size):
    serif = 'Serif' in name
    bold = 'Bold' in name
    liberation = ('LiberationSerif' if serif else 'LiberationSans') + ('-Bold.ttf' if bold else '-Regular.ttf')
    mac = ('Georgia' if serif else 'Arial') + (' Bold.ttf' if bold else '.ttf')
    candidates = [FONTS / name, Path('/usr/share/fonts/truetype/liberation2') / liberation,
                  Path('/usr/share/fonts/truetype/liberation') / liberation,
                  Path('/System/Library/Fonts/Supplemental') / mac,
                  Path('/Library/Fonts') / mac, name]
    for candidate in candidates:
        try:
            return ImageFont.truetype(str(candidate), size)
        except OSError:
            continue
    # Pillow bundles a scalable fallback; no operating-system font installation
    # is required for generating a usable emergency card.
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def lines(draw, text, selected_font, width):
    result, line = [], ''
    for word in text.split():
        trial = (line + ' ' + word).strip()
        if line and draw.textlength(trial, font=selected_font) > width:
            result.append(line)
            line = word
        else:
            line = trial
    if line:
        result.append(line)
    return result


def original_card(day, reference, quote, path, translation=CREDIT):
    image = Image.new('RGB', (1200, 675), '#f8f2e7')
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1200, 16), fill='#a17c49')
    draw.rounded_rectangle((38, 38, 1162, 637), radius=18, outline='#c6a674', width=2)
    draw.line((600, 63, 600, 128), fill='#9d753c', width=6)
    draw.line((577, 85, 623, 85), fill='#9d753c', width=6)
    draw.text((600, 160), 'EVANGELIO DEL DÍA', font=font('DejaVuSans-Bold.ttf', 30), fill='#5b4b36', anchor='mm')
    draw.text((600, 203), day.strftime('%d/%m/%Y'), font=font('DejaVuSans.ttf', 23), fill='#76654f', anchor='mm')
    for size in range(48, 26, -2):
        selected = font('DejaVuSerif.ttf', size)
        wrapped = lines(draw, '«' + quote + '»', selected, 1010)
        if len(wrapped) <= 4 and all(draw.textlength(line, font=selected) <= 1010 for line in wrapped):
            break
    else:
        raise ValueError('Texto demasiado largo para la tarjeta')
    start = 355 - (len(wrapped) - 1) * (size + 12) / 2
    for index, line in enumerate(wrapped):
        draw.text((600, start + index * (size + 12)), line, font=selected, fill='#342a21', anchor='mm')
    ref_size = 29
    while ref_size > 16 and draw.textlength(reference, font=font('DejaVuSans-Bold.ttf', ref_size)) > 1040:
        ref_size -= 1
    draw.text((600, 520), reference, font=font('DejaVuSans-Bold.ttf', ref_size), fill='#7b5836', anchor='mm')
    draw.text((600, 561), credit_line(translation), font=font('DejaVuSans.ttf', 18), fill='#76654f', anchor='mm')
    draw.text((600, 603), 'PARROQUIA DE SAN LORENZO MÁRTIR · SEVILLA', font=font('DejaVuSans.ttf', 18), fill='#5b4b36', anchor='mm')
    output = io.BytesIO()
    image.save(output, 'PNG')
    _atomic(path, output.getvalue())


def valid_url(url):
    if not isinstance(url, str):
        return False
    try:
        parsed = urllib.parse.urlparse(url)
        decoded_path = urllib.parse.unquote(parsed.path)
        return (parsed.scheme == 'https' and parsed.hostname == ALLOWED
                and not parsed.username and not parsed.password and not parsed.fragment
                and parsed.port in (None, 443) and decoded_path.startswith('/wp-content/uploads/')
                and '\\' not in decoded_path and not any(part in ('.', '..') for part in decoded_path.split('/')))
    except ValueError:
        return False


def allowed_image_redirect(original, final):
    return valid_url(original) and valid_url(final)


def _decode_image(raw, normalized=False):
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError('Imagen vacía o demasiado grande')
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in (('JPEG',) if normalized else ('JPEG', 'PNG', 'WEBP')):
                raise ValueError('Formato de imagen inválido')
            width, height = image.size
            if (min(width, height) < 200 or width * height > MAX_PIXELS
                    or max(width, height) / min(width, height) > 8):
                raise ValueError('Dimensiones de imagen no utilizables')
            if getattr(image, 'n_frames', 1) != 1:
                raise ValueError('La imagen debe ser estática')
            if normalized and max(width, height) > 1600:
                raise ValueError('La caché no contiene una imagen normalizada')
            image.verify()
        with Image.open(io.BytesIO(raw)) as image:
            image.load()
            result = ImageOps.exif_transpose(image).convert('RGB')
            result.thumbnail((1600, 1600))
            return result


def source_image(url, path):
    if not valid_url(url):
        raise ValueError('URL de imagen no autorizada')
    with open_checked(url, allowed=allowed_image_redirect, timeout=15) as response:
        if (not allowed_image_redirect(url, response.url)
                or response.headers.get_content_type() not in ('image/jpeg', 'image/png', 'image/webp')):
            raise ValueError('Destino de imagen inválido')
        raw = response.read(MAX_BYTES + 1)
        resolved = response.url
    image = _decode_image(raw)
    output = io.BytesIO()
    image.save(output, 'JPEG', quality=88, optimize=True)
    normalized = output.getvalue()
    _atomic(path, normalized)
    return {'width': image.width, 'height': image.height, 'resolved_url': resolved,
            'bytes': len(normalized), 'sha256': hashlib.sha256(normalized).hexdigest()}


def _source_page(day):
    return 'https://' + ALLOWED + '/palabraviva-' + day.strftime('%d-%m-%y') + '/'


def cached_image(day, reference, source_url=None, cache=IMAGE_CACHE):
    cache = Path(cache)
    path = cache / (day.isoformat() + '.jpg')
    metadata_path = path.with_suffix('.json')
    if not path.exists():
        return None
    try:
        with path.open('rb') as stream:
            raw = stream.read(MAX_BYTES + 1)
        image = _decode_image(raw, normalized=True)
        digest = hashlib.sha256(raw).hexdigest()
        def valid_metadata(value):
            return (value.get('schema_version') == 1 and value.get('date') == day.isoformat()
                    and value.get('reference') == reference
                    and value.get('source_page') == _source_page(day)
                    and valid_url(value.get('source_url')) and valid_url(value.get('resolved_url'))
                    and (source_url is None or value.get('source_url') == source_url)
                    and value.get('sha256') == digest and value.get('bytes') == len(raw)
                    and value.get('width') == image.width and value.get('height') == image.height)
        metadata = read_store_json(metadata_path, valid_metadata)
        if not valid_metadata(metadata):
            return None
        return path, metadata
    except (OSError, ValueError, TypeError, SyntaxError, EOFError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        return None


def cache_primary(day, reference, source_url, source_page, cache=IMAGE_CACHE):
    if source_page != _source_page(day):
        raise ValueError('La imagen no procede del artículo de esa fecha')
    path = Path(cache) / (day.isoformat() + '.jpg')
    details = source_image(source_url, path)
    metadata = dict(details, schema_version=1, date=day.isoformat(), reference=reference,
                    source_url=source_url, source_page=source_page,
                    retrieved_at=dt.datetime.now(dt.timezone.utc).isoformat())
    # Metadata is a complete, reproducible image record. Replace a corrupt
    # metadata file only after downloading and validating the image itself.
    from almacenamiento import replace_from_verified_source
    validator = lambda value: value == metadata
    replace_from_verified_source(metadata, path.with_suffix('.json'), validator)
    return path, metadata


def prune_cache(start, cache=IMAGE_CACHE, max_bytes=CACHE_MAX_BYTES):
    """Keep the recent 30 days and next month, within a fixed storage budget."""
    cache = Path(cache)
    if not cache.exists():
        return 0
    grouped = {}
    for path in cache.iterdir():
        match = re.fullmatch(r'(\d{4}-\d{2}-\d{2})\.(?:jpg|json(?:\.bak)?)', path.name)
        if not match or not path.is_file():
            continue
        try:
            day = dt.date.fromisoformat(match[1])
        except ValueError:
            continue
        grouped.setdefault(day, []).append(path)
    removed = 0
    for day in list(grouped):
        if not start - dt.timedelta(days=30) <= day <= start + dt.timedelta(days=31):
            for path in grouped.pop(day):
                path.unlink(missing_ok=True)
                removed += 1
    total = sum(path.stat().st_size for paths in grouped.values() for path in paths)
    # Preserve the dates nearest today if the byte budget is exhausted.
    for day in sorted(grouped, key=lambda value: (abs((value-start).days), value < start), reverse=True):
        if total <= max_bytes:
            break
        for path in grouped[day]:
            total -= path.stat().st_size
            path.unlink(missing_ok=True)
            removed += 1
    return removed


def _alt_text(day, post, primary):
    if primary:
        return (f"Imagen de Sevilla Siempre Adelante que acompaña al Evangelio del {day:%d/%m/%Y}. "
                f"Lectura: {post['reference']}. Cita del texto: «{post['quote']}».")
    return (f"Tarjeta de fondo crema con una cruz y el Evangelio del {day:%d/%m/%Y}: "
            f"«{post['quote']}». {post['reference']}. Parroquia de San Lorenzo Mártir, Sevilla.")


def render_preview(plan, out, start, horizon, missing):
    out = Path(out)
    grouped = {}
    for post in plan:
        grouped.setdefault(post['fecha'], []).append(post)
    sections = []
    for offset in range(horizon):
        day = start + dt.timedelta(days=offset)
        cards = []
        for post in grouped.get(day.isoformat(), []):
            gospel = post.get('id', '').startswith('evangelio-')
            picture = ''
            filename = post.get('image_file')
            if filename and Path(filename).name == filename:
                path = out / filename
                mime = 'image/png' if path.suffix == '.png' else 'image/jpeg'
                raw = path.read_bytes()
                if len(raw) <= MAX_BYTES:
                    encoded = base64.b64encode(raw).decode('ascii')
                    picture = f'<img src="data:{mime};base64,{encoded}" alt="{escape(post.get("alt_text", "Imagen del Evangelio"), quote=True)}" loading="lazy">'
            hour = post.get('hora', '')[11:16]
            label = 'Evangelio del día' if gospel else post.get('nombre', 'Celebración')
            origin = post.get('image_origin') or 'Calendario parroquial'
            cards.append('<article class="card"><div class="card-head"><span>' + escape(label) +
                         '</span><time>' + escape(hour) + '</time></div>' + picture +
                         '<div class="body"><pre>' + escape(post.get('texto', '')) +
                         '</pre><p class="origin">' + escape(origin) + '</p></div></article>')
        if day.isoformat() in missing:
            cards.insert(0, '<article class="pending"><strong>Evangelio pendiente</strong><p>Aún no hay un texto o una imagen verificable para este día.</p></article>')
        sections.append('<section><h2>' + escape(day.strftime('%d/%m/%Y')) + '</h2><div class="grid">' + ''.join(cards) + '</div></section>')
    ready = horizon - len(missing)
    end = start + dt.timedelta(days=horizon-1)
    html = '''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>San Lorenzo · Vista previa</title><style>
:root{color-scheme:light;--ink:#302b24;--muted:#6b6257;--gold:#8b6539;--line:#ded5c7}
*{box-sizing:border-box}body{margin:0;background:#f6f2eb;color:var(--ink);font:16px/1.6 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{max-width:1180px;margin:auto;padding:40px 24px 70px}.eyebrow{letter-spacing:.18em;text-transform:uppercase;font-size:12px;color:var(--gold);font-weight:700}
h1{font-family:Georgia,serif;font-size:clamp(34px,5vw,56px);line-height:1.13;font-weight:400;margin:14px 0 16px}.intro{max-width:680px;color:var(--muted)}
.stats{display:flex;flex-wrap:wrap;gap:12px;margin:26px 0 42px}.stat{padding:14px 20px;background:#fff;border:1px solid var(--line);border-radius:12px}.stat strong{font-size:23px;margin-right:8px;color:var(--gold)}
h2{font-size:17px;font-weight:650;margin:32px 0 12px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr));gap:22px;align-items:start}
.card{background:#fff;border:1px solid var(--line);border-radius:15px;overflow:hidden;max-width:700px}.card-head{display:flex;justify-content:space-between;gap:15px;padding:14px 19px;font-size:13px;font-weight:650;border-bottom:1px solid #eee6dc}.card-head time{color:var(--muted)}
.card img{display:block;width:100%;max-height:440px;object-fit:contain;background:#f3eee5}.body{padding:20px}pre{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere;margin:0}.origin{font-size:12px;color:var(--muted);margin:18px 0 0;padding-top:12px;border-top:1px solid #eee6dc}
.pending{border:1px solid #bd8f42;background:#fff7e6;border-radius:12px;padding:20px}.pending p{margin:5px 0 0}.footer{margin-top:42px;padding-top:20px;border-top:1px solid var(--line);color:var(--muted);font-size:13px}a{color:#755227}a:focus-visible{outline:3px solid #8b6539;outline-offset:3px}
@media print{body{background:white}main{padding:12px}.card{break-inside:avoid}.stats{margin-bottom:20px}a{display:none}}
</style></head><body><main><p class="eyebrow">Parroquia de San Lorenzo Mártir · Sevilla</p><h1>La Palabra, cada día.</h1>
<p class="intro">Vista previa de los Evangelios y celebraciones preparados. Horarios de Sevilla. Las imágenes están incluidas en este archivo para consultarlo sin conexión.</p>'''
    html += ('<div class="stats"><div class="stat"><strong>' + str(ready) + '/' + str(horizon) +
             '</strong> Evangelios preparados</div><div class="stat"><strong>' + str(len(plan)) +
             '</strong> textos en el plan</div><div class="stat">' + start.strftime('%d/%m/%Y') + ' — ' + end.strftime('%d/%m/%Y') + '</div></div>')
    html += ''.join(sections)
    html += '<p class="footer">Simulación local. Este archivo no envía publicaciones a ninguna red. <a href="plan.json" download>Consultar el plan JSON</a></p></main></body></html>'
    _atomic(out / 'index.html', html.encode('utf-8'))


def build(start, horizon, out, offline=False, *, refs_path=STORE, posts_path=POSTS,
          bible_cache=BIBLE, image_cache=IMAGE_CACHE):
    if not 1 <= horizon <= 31:
        raise ValueError('Horizonte inválido')
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    refs, posts = load(refs_path), load(posts_path)
    end = start + dt.timedelta(days=horizon-1)
    result, missing = [], []
    cache_hits = 0
    for offset in range(horizon):
        day = start + dt.timedelta(days=offset)
        key = day.isoformat()
        reference, post = refs.get(key, {}), posts.get(key, {})
        if not validate_post(day, reference, post, cache=bible_cache, offline=True):
            missing.append(key)
            continue
        try:
            fallback = out / (key + '-propia.png')
            original_card(day, post['reference'], post['quote'], fallback, post['translation'])
            candidate = post.get('image_candidate')
            photo = cached_image(day, post['reference'], candidate, image_cache)
            if photo:
                cache_hits += 1
            if photo is None and not offline and valid_url(candidate):
                try:
                    local = reference.get('sources', {}).get('Sevilla', {})
                    photo = cache_primary(day, post['reference'], candidate, local.get('url'), image_cache)
                except (OSError, ValueError, TypeError, SyntaxError, EOFError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
                    print('IMAGEN RESPALDO', key, str(exc)[:160])
            primary = photo is not None
            image = fallback
            if primary:
                image = out / (key + '-sevilla.jpg')
                _atomic(image, photo[0].read_bytes())
            origin = 'Sevilla Siempre Adelante' if primary else 'Tarjeta propia'
            image_credit = 'Sevilla Siempre Adelante' if primary else 'Parroquia de San Lorenzo Mártir'
            final_text = post['texto'] + '\nImagen: ' + image_credit
            if weighted_length(final_text) > 280:
                raise ValueError('Publicación con crédito supera la longitud permitida')
            result.append(dict(post, texto_base=post['texto'], texto=final_text,
                               sha256=hashlib.sha256(final_text.encode()).hexdigest(),
                               image_file=image.name, image_origin=origin, image_credit=image_credit,
                               image_source_url=photo[1]['source_url'] if primary else None,
                               alt_text=_alt_text(day, post, primary), fallback_file=fallback.name,
                               fallback_sha256=hashlib.sha256(fallback.read_bytes()).hexdigest(),
                               image_sha256=hashlib.sha256(image.read_bytes()).hexdigest()))
        except (OSError, ValueError, TypeError) as exc:
            print('PENDIENTE IMAGEN', key, str(exc)[:160])
            missing.append(key)
    for year in range(start.year, end.year+1):
        for row in fechas(year):
            if start <= dt.date.fromisoformat(row['fecha']) <= end:
                result.append(dict(row, image_file=None, image_origin=None, alt_text=None))
    result.sort(key=lambda row: row['hora'])
    if len({row['hora'] for row in result}) != len(result):
        raise ValueError('Horarios duplicados')
    if len({(row['fecha'], row['id']) for row in result}) != len(result):
        raise ValueError('Identificadores duplicados')
    removed = prune_cache(start, image_cache)
    _atomic(out / 'plan.json', (json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8'))
    state = {'start': str(start), 'days': horizon, 'gospels_ready': horizon-len(missing),
             'missing': missing, 'posts_total': len(result), 'cached_primary_images_used': cache_hits,
             'image_cache_files_removed': removed, 'offline': offline, 'published': False}
    _atomic(out / 'estado.json', (json.dumps(state, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    render_preview(result, out, start, horizon, missing)
    print('Evangelios completos:', horizon-len(missing), '/', horizon, '; total publicaciones:', len(result))
    return missing


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--start', type=dt.date.fromisoformat,
                        default=dt.datetime.now(ZoneInfo('Europe/Madrid')).date())
    parser.add_argument('--horizon', type=int, default=7)
    parser.add_argument('--out', type=Path, default=Path('simulacion'))
    parser.add_argument('--offline', action='store_true')
    args = parser.parse_args()
    if not 1 <= args.horizon <= 31:
        parser.error('Horizonte inválido')
    if build(args.start, args.horizon, args.out, args.offline):
        raise SystemExit('Hay días sin publicación completa')


if __name__ == '__main__':
    main()
