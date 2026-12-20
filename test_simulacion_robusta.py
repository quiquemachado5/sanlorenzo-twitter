import copy
import datetime as dt
from email.message import Message
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from almacenamiento import backup_path
from preparar_publicaciones import gospel_post, weighted_length
from reserva_evangelios import save
import simular

DAY = dt.date(2026, 12, 16)
REF = 'Lc 7, 19-23'
URL = 'https://www.archisevillasiempreadelante.org/wp-content/uploads/2026/12/imagen.jpg'
PAGE = 'https://www.archisevillasiempreadelante.org/palabraviva-16-12-26/'
QUOTE = 'Esta frase sintética sirve para comprobar imágenes y textos en las pruebas.'
ROW = {'date': DAY.isoformat(), 'reference': REF, 'verified_by': 3,
       'image': URL, 'sources': {
           'Dominicos': {'reference': REF, 'url': 'https://www.dominicos.org/'},
           'Lecturas del Día': {'reference': REF, 'url': 'https://lecturasdeldia.org/'},
           'Sevilla': {'reference': REF, 'url': PAGE, 'image': URL, 'quote': QUOTE}}}


def image_bytes(mode='RGB', size=(640, 480), image_format='PNG'):
    stream = io.BytesIO()
    Image.new(mode, size, 'white').save(stream, image_format)
    return stream.getvalue()


class Response(io.BytesIO):
    def __init__(self, raw, url=URL, content_type='image/png'):
        super().__init__(raw)
        self.url = url
        self.headers = Message()
        self.headers['Content-Type'] = content_type


class ImageReliability(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.cache = self.root / 'imagenes'
        self.refs = self.root / 'evangelios.json'
        self.posts = self.root / 'publicaciones.json'
        self.bible = self.root / 'biblia'
        self.bible.mkdir()
        save({DAY.isoformat(): copy.deepcopy(ROW)}, self.refs)
        save({DAY.isoformat(): gospel_post(DAY, ROW, self.bible, offline=True)}, self.posts)

    def tearDown(self):
        self.temporary.cleanup()

    def prepare_photo(self):
        with patch('simular.open_checked', return_value=Response(image_bytes())):
            return simular.cache_primary(DAY, REF, URL, PAGE, self.cache)

    def build(self, out, offline=True):
        return simular.build(DAY, 1, out, offline, refs_path=self.refs,
                             posts_path=self.posts, bible_cache=self.bible, image_cache=self.cache)

    def test_download_normalizes_and_restricts_redirects(self):
        output = self.root / 'normalized.jpg'
        with patch('simular.open_checked', return_value=Response(image_bytes('RGBA'))) as opener:
            details = simular.source_image(URL, output)
        allowed = opener.call_args.kwargs['allowed']
        self.assertFalse(allowed(URL, 'https://example.com/image.jpg'))
        self.assertFalse(allowed(URL, 'http://www.archisevillasiempreadelante.org/wp-content/uploads/a.jpg'))
        self.assertEqual(details['sha256'], hashlib.sha256(output.read_bytes()).hexdigest())
        with Image.open(output) as image:
            self.assertEqual(image.format, 'JPEG')
            self.assertEqual(image.mode, 'RGB')
            self.assertFalse(image.getexif())

    def test_invalid_urls_rejected_before_fetching(self):
        invalid = [URL.replace('https:', 'http:'), URL.replace('org/', 'org:123/'),
                   'https://user:password@www.archisevillasiempreadelante.org/wp-content/uploads/a.jpg',
                   'https://www.archisevillasiempreadelante.org/wp-content/uploads/%2e%2e/a.jpg',
                   'https://www.archisevillasiempreadelante.org.example.com/wp-content/uploads/a.jpg']
        with patch('simular.open_checked') as opener:
            for url in invalid:
                with self.subTest(url=url), self.assertRaises(ValueError):
                    simular.source_image(url, self.root / 'bad.jpg')
        opener.assert_not_called()

    def test_invalid_mime_oversize_or_tiny_image_does_not_create_output(self):
        output = self.root / 'bad.jpg'
        with patch('simular.open_checked', return_value=Response(b'<html>failure</html>', content_type='text/html')):
            with self.assertRaises(ValueError):
                simular.source_image(URL, output)
        with patch('simular.open_checked', return_value=Response(image_bytes(size=(10, 10)))):
            with self.assertRaises(ValueError):
                simular.source_image(URL, output)
        with patch('simular.MAX_BYTES', 100), patch('simular.open_checked', return_value=Response(image_bytes())):
            with self.assertRaises(ValueError):
                simular.source_image(URL, output)
        self.assertFalse(output.exists())

    def test_pixel_limit_is_checked_before_normalizing(self):
        with patch('simular.MAX_PIXELS', 1_000), patch('simular.open_checked', return_value=Response(image_bytes())):
            with self.assertRaises(ValueError):
                simular.source_image(URL, self.root / 'too-many-pixels.jpg')

    def test_bundled_font_works_when_system_fonts_are_missing(self):
        original = simular.ImageFont.truetype
        def missing_disk_font(value, *args, **kwargs):
            if isinstance(value, (str, Path)):
                raise OSError('Simulated machine without external fonts')
            return original(value, *args, **kwargs)
        with patch('simular.ImageFont.truetype', side_effect=missing_disk_font):
            selected = simular.font('DejaVuSans.ttf', 24)
            self.assertGreater(selected.getbbox('Señor')[2], 0)

    def test_offline_uses_primary_cache_and_always_generates_own_card(self):
        self.prepare_photo()
        out = self.root / 'offline'
        with patch('simular.open_checked', side_effect=AssertionError('Offline must not fetch')):
            self.assertEqual(self.build(out), [])
        plan = json.loads((out / 'plan.json').read_text())
        post = next(row for row in plan if row['id'].startswith('evangelio-'))
        self.assertEqual(post['image_origin'], 'Sevilla Siempre Adelante')
        self.assertTrue((out / post['fallback_file']).exists())
        self.assertTrue((out / post['image_file']).exists())
        self.assertIn('16/12/2026', post['alt_text'])
        self.assertLessEqual(weighted_length(post['texto']), 280)
        preview = (out / 'index.html').read_text()
        self.assertIn('data:image/jpeg;base64,', preview)
        self.assertNotIn('<script', preview)
        self.assertNotIn('<link', preview)
        self.assertEqual(json.loads((out / 'estado.json').read_text())['cached_primary_images_used'], 1)

    def test_corrupt_primary_falls_back_offline(self):
        path, _ = self.prepare_photo()
        path.write_bytes(b'broken image bytes')
        out = self.root / 'offline'
        with patch('simular.open_checked', side_effect=AssertionError('Offline must not fetch')):
            self.assertEqual(self.build(out), [])
        post = json.loads((out / 'plan.json').read_text())[0]
        self.assertEqual(post['image_origin'], 'Tarjeta propia')
        self.assertEqual(post['image_file'], post['fallback_file'])
        self.assertIn('data:image/png;base64,', (out / 'index.html').read_text())

    def test_mismatched_date_passage_or_url_cannot_reuse_photo(self):
        self.prepare_photo()
        self.assertIsNone(simular.cached_image(DAY, 'Lc 7, 24-30', URL, self.cache))
        self.assertIsNone(simular.cached_image(DAY, REF, URL.replace('imagen', 'otra'), self.cache))
        metadata_path = self.cache / (DAY.isoformat() + '.json')
        metadata = json.loads(metadata_path.read_text())
        metadata['date'] = '2026-12-17'
        metadata_path.write_text(json.dumps(metadata))
        backup_path(metadata_path).write_text(json.dumps(metadata))
        self.assertIsNone(simular.cached_image(DAY, REF, URL, self.cache))

    def test_wrong_article_date_blocks_caching_before_download(self):
        with patch('simular.source_image') as downloader:
            with self.assertRaises(ValueError):
                simular.cache_primary(DAY, REF, URL, PAGE.replace('16-12', '17-12'), self.cache)
        downloader.assert_not_called()

    def test_cache_retention_and_budget_preserve_nearest_dates(self):
        self.cache.mkdir()
        old = DAY - dt.timedelta(days=31)
        future = DAY + dt.timedelta(days=10)
        for day in (old, DAY, future):
            (self.cache / (day.isoformat() + '.jpg')).write_bytes(b'x' * 200)
        simular.prune_cache(DAY, self.cache, max_bytes=250)
        self.assertEqual([path.name for path in self.cache.iterdir()], [DAY.isoformat() + '.jpg'])

    def test_unverified_post_is_missing_even_if_hash_is_recalculated(self):
        post = gospel_post(DAY, ROW, self.bible, offline=True)
        post['quote'] = 'Esta frase falsa no estaba en la fuente de prueba.'
        post['texto'] = post['texto'].replace(QUOTE, post['quote'])
        post['sha256'] = hashlib.sha256(post['texto'].encode()).hexdigest()
        save({DAY.isoformat(): post}, self.posts)
        out = self.root / 'invalid'
        self.assertEqual(self.build(out), [DAY.isoformat()])
        self.assertIn('Evangelio pendiente', (out / 'index.html').read_text())

    def test_preview_escapes_all_source_text(self):
        plan = [{'fecha': DAY.isoformat(), 'hora': DAY.isoformat() + 'T09:00:00+01:00',
                 'id': 'test', 'nombre': '<script>alert(1)</script>',
                 'texto': 'Texto <img src=x onerror=alert(1)> & prueba', 'image_file': None}]
        simular.render_preview(plan, self.root, DAY, 1, [])
        html = (self.root / 'index.html').read_text()
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('&lt;img src=x onerror=alert(1)&gt;', html)
        self.assertNotIn('<script>', html)
        self.assertNotIn('<img src=x', html)


if __name__ == '__main__':
    unittest.main()
