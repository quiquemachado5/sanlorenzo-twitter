import datetime as dt
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evangelio_referencias import allowed_redirect,normalize,official_reference,common_passage,sevilla_quote
from preparar_publicaciones import chapter,quote_for,verse_candidates,format_post,gospel_post,LOCAL_CREDIT
from reserva_evangelios import verified

DAY=dt.date(2026,12,16)
REF='Lc 7, 19-23'
ROW={'date':DAY.isoformat(),'reference':REF,'verified_by':2,
     'sources':{'Dominicos':{'reference':REF,'url':'https://www.dominicos.org/'},
                'Lecturas del Día':{'reference':REF,'url':'https://lecturasdeldia.org/'}}}
# Synthetic fixtures; not actual Biblical text or production data.
DATA={'work':'es-torres-amat-1884','book':'LUK','chapter':7,'licence':'CC0-1.0','verses':[
    {'n':18,'text':'Este versículo está fuera del intervalo y nunca debe seleccionarse.'},
    {'n':19,'text':'Esta frase de prueba está dentro de la lectura.'},
    {'n':23,'text':'Esta es otra frase completa de prueba.'},
    {'n':24,'text':'Otro versículo fuera del intervalo de la lectura.'}]}

class Publicaciones(unittest.TestCase):
    def test_redirect(self):
        u='https://www.dominicos.org/predicacion/evangelio-del-dia/07-01-2027/'
        self.assertTrue(allowed_redirect(u,'https://www.dominicos.org/predicacion/homilia/7-1-2027/'))
        self.assertFalse(allowed_redirect(u,'https://www.dominicos.org/predicacion/homilia/8-1-2027/'))
        self.assertFalse(allowed_redirect(u,'https://example.com/predicacion/homilia/7-1-2027/'))
    def test_cee(self):
        self.assertEqual(official_reference(dt.date(2026,12,24))[0],'Lc 1, 67-79')
        self.assertEqual(official_reference(dt.date(2027,1,7))[0],'Mt 4, 12-17.23-25')
        self.assertIsNone(official_reference(dt.date(2029,1,7)))
    def test_normalize(self):
        self.assertEqual(normalize('Jn','1, 6-8. 19–28'),'Jn 1, 6-8.19-28')
    def test_partial_consensus(self):
        def records(*refs):
            return {str(i):{'reference':r} for i,r in enumerate(refs)}
        self.assertEqual(common_passage(records('Mc 1, 21-28','Mc 1, 21b-28')),'Mc 1, 21b-28')
        self.assertIsNone(common_passage(records('Mc 1, 21a-28','Mc 1, 21b-28')))
        self.assertIsNone(common_passage(records('Mc 1, 21-28','Lc 1, 21-28')))
    def test_local_quote(self):
        phrase='Esta es una frase sintética para probar el extractor.'
        body='Lectura del santo Evangelio según san Lucas (7, 19-23) «'+phrase+'» Palabra del Señor Comentario: «No tomar este texto del comentario».'
        self.assertEqual(sevilla_quote(body,REF),phrase)
        self.assertIsNone(sevilla_quote(body,'Lc 7, 20-23'))
        row=dict(ROW,sources=dict(ROW['sources'],Sevilla={'reference':REF,'url':'https://www.archisevillasiempreadelante.org/palabraviva-16-12-26/','quote':phrase}))
        with patch('preparar_publicaciones.read_json',side_effect=AssertionError('No consultar Biblia si hay frase válida')):
            p=gospel_post(DAY,row,offline=True)
        self.assertEqual(p['quote'],phrase)
        self.assertEqual(p['translation'],LOCAL_CREDIT)
        self.assertNotIn('Sevilla Siempre Adelante',p['texto'])
    def test_intervals(self):
        self.assertEqual(verse_candidates('Jn 1, 6-8.19-28')[2],list(range(6,9))+list(range(19,29)))
        self.assertEqual(verse_candidates('Lc 4, 14-22a')[2],list(range(14,22)))
    def test_quote_offline(self):
        with TemporaryDirectory() as d:
            cache=Path(d)
            with patch('preparar_publicaciones.read_json',return_value=DATA):
                quote=quote_for(REF,cache)
            with patch('preparar_publicaciones.read_json',side_effect=AssertionError('No debe consultar Internet')):
                post=gospel_post(DAY,ROW,cache,offline=True)
            self.assertEqual(post['quote'],quote['quote'])
            self.assertIn(post['verse'],['Lc 7, 19','Lc 7, 23'])
            self.assertIn('16/12/2026',post['texto'])
            self.assertEqual(post['hora'],'2026-12-16T08:00:00+01:00')
            self.assertNotIn('fuera',post['quote'])
    def test_reject_bad_license(self):
        with TemporaryDirectory() as d:
            with patch('preparar_publicaciones.read_json',return_value=dict(DATA,licence='unknown')):
                with self.assertRaises(ValueError): chapter('LUK',7,Path(d))
    def test_bad_consensus(self):
        bad=dict(ROW,sources={'a':{'reference':REF},'b':{'reference':'Mt 1, 18-24'}})
        self.assertFalse(verified(bad,DAY))
    def test_dst(self):
        with TemporaryDirectory() as d:
            cache=Path(d)
            with patch('preparar_publicaciones.read_json',return_value=DATA):
                row=dict(ROW,date='2027-07-01')
                p=gospel_post(dt.date(2027,7,1),row,cache)
                self.assertEqual(p['hora'],'2027-07-01T08:00:00+02:00')

class Imagenes(unittest.TestCase):
    def test_tarjeta(self):
        from simular import original_card,valid_url
        from PIL import Image
        with TemporaryDirectory() as d:
            p=Path(d)/'imagen.png'
            original_card(DAY,REF,'Esta frase de prueba está dentro de la lectura.',p)
            with Image.open(p) as im: self.assertEqual(im.size,(1200,675))
        self.assertFalse(valid_url('http://www.archisevillasiempreadelante.org/wp-content/uploads/a.jpg'))
        self.assertFalse(valid_url('https://example.com/wp-content/uploads/a.jpg'))
        self.assertTrue(valid_url('https://www.archisevillasiempreadelante.org/wp-content/uploads/a.jpg'))
