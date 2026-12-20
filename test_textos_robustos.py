import copy
import datetime as dt
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from preparar_publicaciones import (
    CREDIT, LOCAL_CREDIT, MAX_IMAGE_CREDIT, build, chapter, fit_quote,
    format_post, gospel_post, quote_budget, quote_for, validate_post, weighted_length,
)

DAY = dt.date(2026, 12, 16)
REF = 'Lc 7, 19-23'
ROW = {'date': DAY.isoformat(), 'reference': REF, 'verified_by': 2,
       'sources': {'Dominicos': {'reference': REF, 'url': 'https://www.dominicos.org/'},
                   'Lecturas del Día': {'reference': REF, 'url': 'https://lecturasdeldia.org/'}}}


def chapter_data(book, num, verses):
    return {'work': 'es-torres-amat-1884', 'book': book, 'chapter': num,
            'licence': 'CC0-1.0', 'verses': [{'n': n, 'text': text} for n, text in verses]}


DATA = chapter_data('LUK', 7, [
    (18, 'Esta frase ajena a la lectura nunca debe utilizarse.'),
    (19, 'Esta frase sintética pertenece al intervalo de prueba.'),
    (20, 'Esta segunda frase sintética corresponde al intervalo.'),
])


class TextIntegrity(unittest.TestCase):
    def test_cross_chapter_selects_second_chapter_when_first_is_missing(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            second = chapter_data('JHN', 19, [(42, 'Esta es una frase sintética dentro del segundo capítulo.'),
                                               (43, 'Esta frase está fuera de la lectura autorizada.')])
            (cache / 'JHN-19.json').write_text(json.dumps(second))
            result = quote_for('Jn 18, 1-19, 42', cache, offline=True)
            self.assertEqual(result['verse'], 'Jn 19, 42')
            self.assertIn('segundo capítulo', result['quote'])

    def test_no_whole_quote_from_partial_only_verse(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            (cache / 'LUK-7.json').write_text(json.dumps(DATA))
            with self.assertRaises(ValueError):
                quote_for('Lc 7, 19a', cache, offline=True)

    def test_image_credit_always_fits_for_primary_and_backup(self):
        for translation in (CREDIT, LOCAL_CREDIT):
            ref = 'Jn 18, 1-19, 42'
            quote = 'Esta frase sintética larga contiene palabras consecutivas suficientes para probar el ajuste de longitud.'
            chosen = fit_quote(quote, quote_budget(DAY, ref, translation))
            final = format_post(DAY, ref, chosen, translation) + '\nImagen: ' + MAX_IMAGE_CREDIT
            self.assertLessEqual(weighted_length(final), 280)
            if chosen != quote:
                self.assertTrue(quote.startswith(chosen[:-1]))
                self.assertTrue(chosen.endswith('…'))

    def test_cannot_validate_forged_hash_with_quote_from_other_verse(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            with patch('preparar_publicaciones.read_json', return_value=DATA):
                post = gospel_post(DAY, ROW, cache)
            self.assertTrue(validate_post(DAY, ROW, post, cache))
            post['quote'] = DATA['verses'][0]['text']
            post['texto'] = format_post(DAY, REF, post['quote'], CREDIT)
            post['sha256'] = hashlib.sha256(post['texto'].encode()).hexdigest()
            self.assertFalse(validate_post(DAY, ROW, post, cache))

    def test_identity_date_time_and_source_changes_invalidate_post(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            with patch('preparar_publicaciones.read_json', return_value=DATA):
                post = gospel_post(DAY, ROW, cache)
            for key, wrong in [('id', 'otro'), ('fecha', '2026-12-17'), ('hora', '2026-12-16T08:00:00+02:00'),
                               ('verse', 'Lc 7, 18'), ('sources', {})]:
                with self.subTest(key=key):
                    bad = dict(post, **{key: wrong})
                    self.assertFalse(validate_post(DAY, ROW, bad, cache))

    def test_duplicate_verse_rejected_instead_of_silently_overwriting(self):
        data = copy.deepcopy(DATA)
        data['verses'].append(dict(data['verses'][0]))
        with TemporaryDirectory() as directory:
            with patch('preparar_publicaciones.read_json', return_value=data):
                with self.assertRaises(ValueError):
                    chapter('LUK', 7, Path(directory))

    def test_corrupted_chapter_can_repair_online_but_not_fake_offline(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            (cache / 'LUK-7.json').write_text('{broken')
            with self.assertRaises(ValueError):
                chapter('LUK', 7, cache, offline=True)
            with patch('preparar_publicaciones.read_json', return_value=DATA):
                verses = chapter('LUK', 7, cache)
            self.assertIn(19, verses)
            with patch('preparar_publicaciones.read_json', side_effect=AssertionError('Network forbidden')):
                self.assertEqual(chapter('LUK', 7, cache, offline=True), verses)

    def test_primary_quote_is_clipped_literally_and_validates(self):
        phrase = 'Esta frase sintética contiene palabras largas suficientes para comprobar la estructura estable en todas las citas'
        phrase = phrase[:110].rsplit(' ', 1)[0]
        row = dict(ROW, sources=dict(ROW['sources'], Sevilla={'reference': REF, 'quote': phrase,
                   'url': 'https://www.archisevillasiempreadelante.org/palabraviva-16-12-26/'}))
        post = gospel_post(DAY, row, offline=True)
        self.assertEqual(post['translation'], LOCAL_CREDIT)
        self.assertTrue(validate_post(DAY, row, post))
        self.assertLessEqual(weighted_length(post['texto'] + '\nImagen: ' + MAX_IMAGE_CREDIT), 280)

    def test_short_offline_preview_does_not_delete_future_reserve(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory) / 'bible'
            store = Path(directory) / 'posts.json'
            with patch('preparar_publicaciones.read_json', return_value=DATA):
                post = gospel_post(DAY, ROW, cache)
            future = DAY + dt.timedelta(days=200)
            existing = {DAY.isoformat(): post, future.isoformat(): {'future': 'preserve'}}
            def fake_load(path=None):
                return {DAY.isoformat(): ROW} if path is None else existing
            with patch('preparar_publicaciones.load', side_effect=fake_load):
                result, missing = build(DAY, 1, offline=True, store=store, cache=cache)
            self.assertEqual(missing, [])
            self.assertIn(future.isoformat(), result)


if __name__ == '__main__':
    unittest.main()
