import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import date
from reserva_evangelios import verified,preview,save,load,refresh

DAY=date(2026,12,16)
ROW={'date':'2026-12-16','reference':'Lc 7, 19-23','verified_by':2,'image':None,
     'sources':{'Dominicos':{'reference':'Lc 7, 19-23','url':'https://www.dominicos.org/predicacion/evangelio-del-dia/16-12-2026/'},
                'Lecturas del Día':{'reference':'Lc 7, 19-23','url':'https://lecturasdeldia.org/2026/12/16/'}}}

class Reserva(unittest.TestCase):
    def test_fecha_incorrecta(self):
        self.assertFalse(verified(ROW,date(2026,12,17)))
    def test_sin_consenso(self):
        self.assertFalse(verified(dict(ROW,verified_by=1),DAY))
    def test_plantilla(self):
        text=preview(ROW,DAY)
        self.assertIn('16/12/2026',text)
        self.assertIn('Lc 7, 19-23',text)
        self.assertLessEqual(len(text),280)
    def test_reserva_offline(self):
        with TemporaryDirectory() as d:
            path=Path(d)/'evangelios.json'
            save({DAY.isoformat():ROW},path)
            with patch('reserva_evangelios.resolve',side_effect=OSError('Sin Internet')):
                rows,missing=refresh(DAY,2,2,path)
            self.assertEqual(rows[DAY.isoformat()],ROW)
            self.assertEqual(len(missing),1)
            self.assertEqual(load(path),rows)
            self.assertIn('Lc 7, 19-23',preview(load(path)[DAY.isoformat()],DAY))
