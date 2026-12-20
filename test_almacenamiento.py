import copy
import datetime as dt
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import almacenamiento as store
from reserva_evangelios import load, save, refresh, verified

DAY = dt.date(2026, 12, 16)
ROW = {'date': DAY.isoformat(), 'reference': 'Lc 7, 19-23', 'verified_by': 2,
       'sources': {
           'Dominicos': {'reference': 'Lc 7, 19-23', 'url': 'https://www.dominicos.org/'},
           'Lecturas del Día': {'reference': 'Lc 7, 19-23', 'url': 'https://lecturasdeldia.org/'}}}


class DurableStore(unittest.TestCase):
    def test_broken_store_recovers_previous_valid_revision(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'data.json'
            save({'revision': 1}, path)
            save({'revision': 2}, path)
            path.write_text('{"revision":', encoding='utf-8')
            with self.assertWarns(RuntimeWarning):
                self.assertEqual(load(path), {'revision': 1})
            self.assertEqual(json.loads(path.read_text()), {'revision': 1})
            self.assertEqual(store.backup_path(path).read_text(), path.read_text())

    def test_initial_snapshot_already_has_recovery_copy(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'data.json'
            save({'safe': 'data'}, path)
            path.unlink()
            with self.assertWarns(RuntimeWarning):
                self.assertEqual(load(path), {'safe': 'data'})

    def test_bad_primary_and_backup_never_become_empty(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'data.json'
            path.write_text('broken')
            store.backup_path(path).write_text('also broken')
            with self.assertRaises(store.StoreError):
                load(path)
            with self.assertRaises(store.StoreError):
                save({'new': 'would destroy old evidence'}, path)
            self.assertEqual(path.read_text(), 'broken')

    def test_failed_replace_keeps_old_json_and_cleans_temporary_files(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'data.json'
            save({'revision': 1}, path)
            original_replace = store.os.replace
            def failing_replace(source, target):
                if Path(target) == path:
                    raise OSError('Simulated power loss before replacing primary')
                original_replace(source, target)
            with patch('almacenamiento.os.replace', side_effect=failing_replace):
                with self.assertRaises(OSError):
                    save({'revision': 2}, path)
            self.assertEqual(load(path), {'revision': 1})
            self.assertEqual(list(Path(directory).glob('.*.tmp')), [])

    def test_strict_json_rejects_duplicate_nan_and_non_object(self):
        for raw in ('{"a":1,"a":2}', '{"x":NaN}', '[1,2]', '\ufffd'):
            with self.subTest(raw=raw), TemporaryDirectory() as directory:
                path = Path(directory) / 'data.json'
                path.write_text(raw)
                with self.assertRaises(store.StoreError):
                    load(path)

    def test_schema_recovery_uses_validated_backup(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'data.json'
            store.write_json({'revision': 1}, path)
            path.write_text('{"wrong_schema":true}')
            with self.assertWarns(RuntimeWarning):
                data = store.read_json(path, lambda value: type(value.get('revision')) is int)
            self.assertEqual(data, {'revision': 1})

    def test_backup_count_is_bounded_and_noop_keeps_mtime(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'data.json'
            for value in range(10):
                save({'revision': value}, path)
            stamp = path.stat().st_mtime_ns
            save({'revision': 9}, path)
            self.assertEqual(path.stat().st_mtime_ns, stamp)
            self.assertEqual(len(list(Path(directory).iterdir())), 2)
            self.assertEqual(json.loads(store.backup_path(path).read_text()), {'revision': 8})

    def test_repair_from_source_requires_complete_validation(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'chapter.json'
            path.write_text('{broken')
            validator = lambda value: value.get('identity') == 'expected' and value.get('full') is True
            with self.assertRaises(store.StoreError):
                store.replace_from_verified_source({'identity': 'wrong'}, path, validator)
            self.assertEqual(path.read_text(), '{broken')
            expected = {'identity': 'expected', 'full': True}
            store.replace_from_verified_source(expected, path, validator)
            self.assertEqual(load(path), expected)
            self.assertEqual(load(store.backup_path(path)), expected)


class ReserveFailures(unittest.TestCase):
    def test_malformed_row_returns_false_instead_of_crashing(self):
        for row in (None, [], 'invalid', dict(ROW, sources={'bad': None}),
                    dict(ROW, verified_by='2'), dict(ROW, verified_by=True),
                    dict(ROW, reference='not a citation'), dict(ROW, reference='Lc 7, 19,,23'),
                    dict(ROW, reference='Lc 99, 19-23')):
            with self.subTest(row=row):
                self.assertFalse(verified(row, DAY))

    def test_same_publisher_does_not_count_twice(self):
        row = dict(ROW, sources={
            'CEE fixed': {'reference': ROW['reference'], 'url': 'https://www.conferenciaepiscopal.es/a/'},
            'CEE PDF': {'reference': ROW['reference'], 'url': 'https://conferenciaepiscopal.es/b.pdf'}})
        self.assertFalse(verified(row, DAY))

    def test_credentials_and_forged_source_host_rejected(self):
        for url in ('https://user:password@www.dominicos.org/',
                    'https://www.dominicos.org.example.com/',
                    'http://www.dominicos.org/', 'https://www.dominicos.org:123/'):
            row = copy.deepcopy(ROW)
            row['sources']['Dominicos']['url'] = url
            self.assertFalse(verified(row, DAY))

    def test_failed_refresh_recovers_backup_and_preserves_valid_day(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'evangelios.json'
            save({DAY.isoformat(): ROW}, path)
            path.write_text('{"truncated')
            with self.assertWarns(RuntimeWarning), patch('reserva_evangelios.resolve', side_effect=OSError('Offline')):
                rows, missing = refresh(DAY, 2, 2, path)
            self.assertEqual(rows[DAY.isoformat()], ROW)
            self.assertEqual(missing, [DAY + dt.timedelta(days=1)])

    def test_bad_date_keys_and_retry_counts_do_not_block_valid_data(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'evangelios.json'
            save({DAY.isoformat(): ROW, 'not-a-date': {}}, path)
            save({DAY.isoformat(): 'broken', 'oops': -3}, path.with_name('intentos.json'))
            with self.assertWarns(RuntimeWarning), patch('reserva_evangelios.resolve', side_effect=OSError('Offline')):
                rows, missing = refresh(DAY, 1, 1, path)
            self.assertEqual(missing, [])
            self.assertEqual(rows, {DAY.isoformat(): ROW})


if __name__ == '__main__':
    unittest.main()
