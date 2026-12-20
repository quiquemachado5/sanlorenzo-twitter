import datetime as dt
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from verificar_offline import NetworkBlocked, NetworkGuard, verify


class PhysicalOffline(unittest.TestCase):
    def test_denies_dns_socket_and_child_process_before_execution(self):
        with NetworkGuard() as guard:
            with self.assertRaises(NetworkBlocked):
                socket.getaddrinfo('localhost', 9)
            with socket.socket() as connection, self.assertRaises(NetworkBlocked):
                connection.connect(('127.0.0.1', 9))
            with self.assertRaises(NetworkBlocked):
                subprocess.Popen(['echo', 'must-not-execute'])
        self.assertIn('socket.getaddrinfo', guard.attempts)
        self.assertIn('socket.connect', guard.attempts)
        self.assertIn('subprocess.Popen', guard.attempts)

    def test_empty_reserve_fails_and_keeps_source_untouched(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / 'reserva'
            source.mkdir()
            (source / 'evangelios.json').write_text('{}\n')
            before = list(source.iterdir())
            report = verify(dt.date(2027, 1, 1), 1, Path(temporary) / 'out', reserve=source)
            self.assertFalse(report['complete'])
            self.assertTrue(report['socket_guard'])
            self.assertEqual(list(source.iterdir()), before)
            proof = json.loads((Path(temporary) / 'out/prueba-offline.json').read_text())
            self.assertFalse(proof['complete'])


if __name__ == '__main__':
    unittest.main()
