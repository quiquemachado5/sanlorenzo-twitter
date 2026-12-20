import copy
import datetime as dt
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from almacenamiento import backup_path
from reserva_evangelios import save
from preparar_publicaciones import gospel_post, format_post
from salud import audit

DAY = dt.date(2026, 12, 16)
NOW = dt.datetime(2026, 12, 16, 12, tzinfo=dt.timezone.utc)
REF = 'Lc 7, 19-23'
DATA = {'work': 'es-torres-amat-1884', 'book': 'LUK', 'chapter': 7,
        'licence': 'CC0-1.0', 'verses': [
            {'n': 19, 'text': 'Esta es una frase sintética para comprobar la integridad.'},
            {'n': 20, 'text': 'Otra frase sintética que sí pertenece a la lectura.'}]}


def reference(day):
    return {'date': day.isoformat(), 'reference': REF, 'verified_by': 2,
            'sources': {
                'Dominicos': {'reference': REF, 'url': 'https://www.dominicos.org/'},
                'Lecturas del Día': {'reference': REF, 'url': 'https://lecturasdeldia.org/'}}}


class HealthAudit(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        root = Path(self.temporary.name)
        self.refs = root / 'evangelios.json'
        self.posts = root / 'publicaciones.json'
        self.bible = root / 'biblia'
        self.bible.mkdir()
        save(DATA, self.bible / 'LUK-7.json')

    def tearDown(self):
        self.temporary.cleanup()

    def report(self, days=1):
        return audit(DAY, days, refs_path=self.refs, posts_path=self.posts,
                     cache=self.bible, now=NOW)

    def seed(self, days):
        refs, posts = {}, {}
        for offset in range(days):
            day = DAY + dt.timedelta(days=offset)
            row = reference(day)
            refs[day.isoformat()] = row
            posts[day.isoformat()] = gospel_post(day, row, self.bible, offline=True)
        save(refs, self.refs)
        save(posts, self.posts)
        return refs, posts

    def test_coverage_counts_gaps_and_ranges_honestly(self):
        refs, posts = self.seed(3)
        missing = (DAY + dt.timedelta(days=1)).isoformat()
        posts.pop(missing)
        save(posts, self.posts)
        report = self.report(3)
        self.assertEqual(report['references_verified'], 3)
        self.assertEqual(report['texts_ready'], 2)
        self.assertEqual(report['consecutive_days_ready'], 1)
        self.assertEqual(report['missing_next_7'], [missing])
        self.assertEqual(len(report['ready_ranges']), 2)
        self.assertEqual(report['health'], 'critical')
        self.assertFalse(report['published'])

    def test_new_hash_cannot_make_invented_quote_valid(self):
        refs, posts = self.seed(1)
        post = posts[DAY.isoformat()]
        post['quote'] = 'Esta frase inventada no aparece en los textos de prueba.'
        post['texto'] = format_post(DAY, REF, post['quote'], post['translation'])
        post['sha256'] = hashlib.sha256(post['texto'].encode()).hexdigest()
        save(posts, self.posts)
        report = self.report()
        self.assertEqual(report['references_verified'], 1)
        self.assertEqual(report['texts_ready'], 0)
        self.assertEqual(report['invalid_prepared_texts'], [DAY.isoformat()])

    def test_unrecoverable_store_is_reported_as_error_not_empty_success(self):
        self.refs.write_text('{broken')
        report = self.report()
        self.assertEqual(report['health'], 'critical')
        self.assertEqual(report['storage_errors'][0]['file'], 'evangelios.json')
        self.assertEqual(self.refs.read_text(), '{broken')

    def test_old_check_is_visible_without_rejecting_valid_offline_text(self):
        refs, posts = self.seed(1)
        refs[DAY.isoformat()]['last_checked_at'] = '2026-12-10T09:00:00+00:00'
        save(refs, self.refs)
        report = self.report()
        self.assertEqual(report['health'], 'ready')
        self.assertEqual(report['near_term_refresh']['stale_or_future_timestamp'], [DAY.isoformat()])
        self.assertEqual(report['scope'], 'verified_references_and_literal_texts')

    def test_corrupt_chapter_is_not_counted_as_offline_reserve(self):
        self.seed(1)
        chapter = self.bible / 'LUK-7.json'
        chapter.write_text('{broken')
        backup_path(chapter).write_text('{also broken')
        report = self.report()
        self.assertEqual(report['offline_chapters'], 0)
        self.assertEqual(report['invalid_chapters'], ['LUK-7.json'])
        self.assertEqual(report['texts_ready'], 0)

    def test_partial_chapter_is_not_counted_as_complete(self):
        self.seed(1)
        report=self.report()
        self.assertEqual(report['offline_chapters'],0)
        self.assertFalse(report['complete_bible_cache'])
        self.assertEqual(report['invalid_chapters'],['LUK-7.json'])

    def test_wrong_date_or_time_is_not_prepared_for_today(self):
        _, posts = self.seed(1)
        posts[DAY.isoformat()]['hora'] = '2026-12-16T08:00:00+02:00'
        save(posts, self.posts)
        self.assertEqual(self.report()['texts_ready'], 0)


if __name__ == '__main__':
    unittest.main()
