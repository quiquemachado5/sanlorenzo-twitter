import unittest
from calendario import fechas,pascua
from datetime import date
class Calendario(unittest.TestCase):
 def test_fechas(self):
  for y in range(2027,2051):
   rows=fechas(y);self.assertEqual(len(rows),80);self.assertEqual(len({r['id'] for r in rows}),80);self.assertEqual(len({r['hora'] for r in rows}),80)
   self.assertTrue(all(len(r['texto'])<=280 for r in rows))
  f={r['id']:r['fecha'] for r in fechas(2027)}
  for k,v in {'pascua':'2027-03-28','ceniza':'2027-02-10','anunciacion':'2027-04-05','pentecostes':'2027-05-16','corpus':'2027-05-30','domund':'2027-10-24','diocesana':'2027-11-07','adv1':'2027-11-28','familia':'2027-12-26'}.items():self.assertEqual(f[k],v,k)
 def test_pascua(self): self.assertEqual(pascua(2028),date(2028,4,16))
