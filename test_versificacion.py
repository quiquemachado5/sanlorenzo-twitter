import datetime as dt
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from preparar_publicaciones import quote_for, gospel_post, validate_post, format_post, CREDIT
from referencias_biblicas import parse_reference
from versificacion import source_to_lectionary, source_verse_allowed, source_chapters_for


class VersificationMapping(unittest.TestCase):
    def test_john_shift_maps_to_modern_verse(self):
        self.assertEqual(source_to_lectionary('Jn', 6, 69), ((6, 68),))
        self.assertTrue(source_verse_allowed(parse_reference('Jn 6, 68-69'), 6, 69))
        self.assertFalse(source_verse_allowed(parse_reference('Jn 6, 60-68'), 6, 70))

    def test_split_source_verse_needs_whole_modern_target(self):
        self.assertEqual(source_to_lectionary('Jn', 6, 51), ((6, 51),))
        self.assertEqual(source_to_lectionary('Jn', 6, 52), ((6, 51),))
        self.assertFalse(source_verse_allowed(parse_reference('Jn 6, 51b-58'), 6, 51))
        self.assertFalse(source_verse_allowed(parse_reference('Jn 6, 51b-58'), 6, 52))
        self.assertTrue(source_verse_allowed(parse_reference('Jn 6, 51-58'), 6, 52))

    def test_merged_verse_cannot_cross_the_reading_boundary(self):
        self.assertEqual(source_to_lectionary('Mt', 17, 14), ((17, 14), (17, 15)))
        self.assertFalse(source_verse_allowed(parse_reference('Mt 17, 14'), 17, 14))
        self.assertTrue(source_verse_allowed(parse_reference('Mt 17, 14-20'), 17, 14))
        self.assertFalse(source_verse_allowed(parse_reference('Mc 4, 35-40'), 4, 40))
        self.assertTrue(source_verse_allowed(parse_reference('Mc 4, 35-41'), 4, 40))
        self.assertFalse(source_verse_allowed(parse_reference('Jn 11, 45-56'), 11, 56))
        self.assertTrue(source_verse_allowed(parse_reference('Jn 11, 45-57'), 11, 56))

    def test_mark_chapter_boundary(self):
        reading = parse_reference('Mc 9, 1')
        self.assertIn(8, source_chapters_for(reading))
        self.assertTrue(source_verse_allowed(reading, 8, 39))
        self.assertFalse(source_verse_allowed(reading, 9, 1))
        self.assertEqual(source_to_lectionary('Mc', 9, 1), ((9, 2),))
        self.assertEqual(source_to_lectionary('Mc', 9, 49), ((9, 50),))

    def test_variable_word_divisions_require_both_neighboring_verses(self):
        self.assertFalse(source_verse_allowed(parse_reference('Lc 7, 19-23'), 7, 19))
        self.assertTrue(source_verse_allowed(parse_reference('Lc 7, 18-23'), 7, 19))
        self.assertFalse(source_verse_allowed(parse_reference('Jn 7, 1-10'), 7, 1))

    def test_historical_absent_verses_are_skipped(self):
        self.assertFalse(source_verse_allowed(parse_reference('Jn 5, 1-16'), 5, 4))
        self.assertFalse(source_verse_allowed(parse_reference('Mt 17, 14-27'), 17, 20))

    def test_quote_metadata_and_validation_use_mapping(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            data = {'work': 'es-torres-amat-1884', 'book': 'JHN', 'chapter': 6, 'licence': 'CC0-1.0',
                    'verses': [{'n': 69, 'text': 'Esta frase sintética pertenece al versículo moderno sesenta y ocho.'},
                               {'n': 68, 'text': 'Este texto anterior pertenece al versículo moderno sesenta y siete.'}]}
            (cache / 'JHN-6.json').write_text(json.dumps(data))
            ref = 'Jn 6, 68-69'
            day = dt.date(2027, 4, 17)
            row = {'date': str(day), 'reference': ref, 'verified_by': 2,
                   'sources': {'Dominicos': {'reference': ref, 'url': 'https://www.dominicos.org/'},
                               'Lecturas del Día': {'reference': ref, 'url': 'https://lecturasdeldia.org/'}}}
            post = gospel_post(day, row, cache, offline=True)
            self.assertEqual(post['verse'], 'Jn 6, 69')
            self.assertEqual(post['lectionary_verses'], ['Jn 6, 68'])
            self.assertTrue(validate_post(day, row, post, cache))
            post['verse'] = 'Jn 6, 68'
            post['lectionary_verses'] = ['Jn 6, 68']
            self.assertFalse(validate_post(day, row, post, cache))

    def test_legacy_post_without_mapping_is_not_reused(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            data = {'work': 'es-torres-amat-1884', 'book': 'LUK', 'chapter': 2, 'licence': 'CC0-1.0',
                    'verses': [{'n': 10, 'text': 'Esta frase sintética prueba la migración de las publicaciones.'}]}
            (cache / 'LUK-2.json').write_text(json.dumps(data))
            ref = 'Lc 2, 1-14'
            day = dt.date(2026, 12, 25)
            row = {'date': str(day), 'reference': ref, 'verified_by': 2,
                   'sources': {'Dominicos': {'reference': ref, 'url': 'https://www.dominicos.org/'},
                               'Lecturas del Día': {'reference': ref, 'url': 'https://lecturasdeldia.org/'}}}
            post = gospel_post(day, row, cache, offline=True)
            self.assertTrue(validate_post(day, row, post, cache))
            post.pop('mapping_version')
            self.assertFalse(validate_post(day, row, post, cache))


if __name__ == '__main__':
    unittest.main()
