import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from precargar_biblia import prefetch


def data(book, chapter):
    return {'work': 'es-torres-amat-1884', 'book': book, 'chapter': chapter,
            'licence': 'CC0-1.0', 'verses': [{'n': number, 'text': 'Esta es una frase sintética para probar el almacén.'}
                                          for number in range(1, (25 if book == 'MAT' else 51) + 1)]}


class PrefetchIntegrity(unittest.TestCase):
    def test_duplicates_and_other_files_cannot_inflate_coverage(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            (cache / 'MAT-1.json').write_text(json.dumps(data('MAT', 1)))
            (cache / 'MAT-copy.json').write_text(json.dumps(data('MAT', 1)))
            (cache / 'JHN-1.json').write_text(json.dumps(data('MAT', 1)))
            with patch('precargar_biblia.EXPECTED_CHAPTERS', (('MAT', 1), ('JHN', 1))):
                report = prefetch(cache, offline=True)
            self.assertEqual(report['valid_chapters'], 1)
            self.assertEqual(report['expected_chapters'], 2)
            self.assertFalse(report['complete_edition_cache'])
            self.assertEqual(report['ignored_extra_files'], ['MAT-copy.json'])
            self.assertIn('JHN-1.json', report['failures'])

    def test_offline_audit_never_downloads_and_hashes_are_reproducible(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            (cache / 'MAT-1.json').write_text(json.dumps(data('MAT', 1)))
            with patch('precargar_biblia.EXPECTED_CHAPTERS', (('MAT', 1),)), \
                    patch('preparar_publicaciones.read_json', side_effect=AssertionError('Network forbidden')):
                first = prefetch(cache, offline=True)
                second = prefetch(cache, offline=True)
            self.assertEqual(first, second)
            self.assertTrue(first['complete_edition_cache'])
            self.assertEqual(len(first['chapters']['MAT-1.json']['sha256']), 64)

    def test_online_fill_then_offline_audit(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            with patch('precargar_biblia.EXPECTED_CHAPTERS', (('MAT', 1),)), \
                    patch('preparar_publicaciones.read_json', return_value=data('MAT', 1)) as download:
                online = prefetch(cache)
                offline = prefetch(cache, offline=True)
            download.assert_called_once()
            self.assertEqual(online, offline)
            self.assertEqual(online['valid_chapters'], 1)

    def test_pool_size_is_bounded(self):
        for workers in (0, 5, True, 1.5):
            with self.subTest(workers=workers), self.assertRaises(ValueError):
                prefetch(workers=workers, offline=True)

    def test_partial_chapter_is_not_counted_as_complete(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            partial = data('MAT', 1)
            partial['verses'].pop(10)
            (cache / 'MAT-1.json').write_text(json.dumps(partial))
            with patch('precargar_biblia.EXPECTED_CHAPTERS', (('MAT', 1),)):
                report = prefetch(cache, offline=True)
            self.assertEqual(report['valid_chapters'], 0)
            self.assertIn('MAT-1.json', report['failures'])


if __name__ == '__main__':
    unittest.main()
