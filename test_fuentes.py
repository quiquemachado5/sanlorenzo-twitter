"""Regressions for actual source formats and liturgical boundaries."""
import datetime as dt
import unittest
from unittest.mock import patch

from evangelio_referencias import (Page, RestrictedRedirect, allowed_redirect,
    annual_cee, citation, common_passage, official_reference, normalize)
from calendario import pascua


class SourceRegressions(unittest.TestCase):
    def test_script_commentary_never_becomes_gospel(self):
        page=Page()
        page.feed('<script>Evangelio según san Juan 1,1-18</script>'
                  '<style>Evangelio según san Lucas 2,1-14</style>'
                  '<p>Lectura del santo Evangelio según san Marcos 1,21-28</p>')
        self.assertEqual(citation(''.join(page.parts)),'Mc 1, 21-28')

    def test_passion_and_long_dash(self):
        self.assertEqual(citation('Pasión de nuestro Señor Jesucristo según san Juan 18, 1 — 19, 42'),
                         'Jn 18, 1-19,42')

    def test_comma_and_dot_same_discontinuous_reading(self):
        self.assertEqual(common_passage({'one':{'reference':'Mt 21, 33-43,45-46'},
                                         'two':{'reference':'Mt 21, 33-43.45-46'}}),
                         'Mt 21, 33-43.45-46')
        self.assertEqual(normalize('Mt','10,34 — 11,1'),'Mt 10, 34-11,1')

    def test_advent_sunday_is_not_dec24_weekday_mass(self):
        self.assertIsNone(official_reference(dt.date(2023,12,24)))
        self.assertEqual(official_reference(dt.date(2026,12,24))[0],'Lc 1, 67-79')

    def test_three_easter_vigil_cycles(self):
        for year,expected in [(2026,'Mt 28, 1-10'),(2027,'Mc 16, 1-7'),(2028,'Lc 24, 1-12')]:
            self.assertEqual(official_reference(pascua(year)-dt.timedelta(days=1))[0],expected)

    def test_all_souls_uses_a_documented_option_not_generic_majority(self):
        day=dt.date(2027,11,2)
        self.assertEqual(official_reference(day)[0],'Jn 14, 1-6')
        self.assertEqual(official_reference(day,'Mt 25, 31-46')[0],'Mt 25, 31-46')
        self.assertEqual(official_reference(day,'Mc 1, 21-28')[0],'Jn 14, 1-6')
        self.assertIsNone(official_reference(dt.date(2027,11,3),'Jn 14, 1-6'))

    def test_short_passion_is_distinct_from_palm_procession(self):
        self.assertEqual(official_reference(dt.date(2027,3,21))[0],'Mc 15, 1-39')

    def test_redirect_credentials_and_different_date_blocked_before_request(self):
        original='https://www.dominicos.org/predicacion/evangelio-del-dia/26-03-2027/'
        for destination in ['https://evil.example/readings',
                'https://user@www.dominicos.org/predicacion/evangelio-del-dia/26-03-2027/',
                'https://www.dominicos.org:444/predicacion/evangelio-del-dia/26-03-2027/',
                'https://www.dominicos.org/predicacion/homilia/27-03-2027/']:
            self.assertFalse(allowed_redirect(original,destination))
            with self.assertRaises(ValueError):
                RestrictedRedirect(original,allowed_redirect).redirect_request(None,None,302,'',{},destination)

    def test_blocked_annual_row_cannot_leak_printed_vigil(self):
        day=dt.date(2027,3,27)
        row={'date':day.isoformat(),'candidates':['Mt 28, 1-10'],
             'preferred_candidates':[],'validation_blocked':'cycle mismatch'}
        data={'2026':{'validated':True,'checked':30,'agree':30,'rows':{day.isoformat():row}}}
        with patch('evangelio_referencias.read_json',return_value=data):
            self.assertIsNone(annual_cee(day))

    def test_source_for_another_civil_day_is_rejected(self):
        from reserva_evangelios import verified
        ref='Lc 1, 26-38'
        row={'date':'2026-12-20','reference':ref,'verified_by':2,'sources':{
            'Sevilla':{'reference':ref,'url':'https://www.archisevillasiempreadelante.org/palabraviva-20-12-25/'},
            'Lecturas':{'reference':ref,'url':'https://lecturasdeldia.org/2026/12/20/'}}}
        self.assertFalse(verified(row,dt.date(2026,12,20)))
        row['sources']['Sevilla']['url']='https://www.archisevillasiempreadelante.org/palabraviva-20-12-26/'
        self.assertTrue(verified(row,dt.date(2026,12,20)))

    def test_two_cee_labels_still_trigger_independent_backups(self):
        from evangelio_referencias import resolve
        day=dt.date(2026,12,24)
        ref='Lc 1, 67-79'
        def fake(name,url,requested):
            if name in ('Vatican News','Opus Dei'):
                return {'reference':ref,'url':url,'date':day.isoformat(),'image':None}
            raise OSError('Primary sources unavailable')
        annual={'reference':ref,'url':'https://www.conferenciaepiscopal.es/calendar.pdf','image':None}
        with patch('evangelio_referencias.source_record',side_effect=fake), patch('evangelio_referencias.annual_cee',return_value=annual):
            row=resolve(day)
        self.assertIn('Vatican News',row['sources'])
        self.assertGreaterEqual(row['verified_by'],2)

    def test_annual_alternative_can_be_identified_by_backup_source(self):
        from evangelio_referencias import resolve
        day=dt.date(2027,3,19)
        ref='Lc 2, 41-51a'
        def fake(name,url,requested):
            if name=='Vatican News':
                return {'reference':ref,'url':url,'date':day.isoformat(),'image':None}
            raise OSError('Unavailable')
        def annual(day,found=None):
            if found and 'Vatican News' in found:
                return {'reference':ref,'url':'https://www.conferenciaepiscopal.es/calendar.pdf','image':None}
            return None
        with patch('evangelio_referencias.source_record',side_effect=fake), patch('evangelio_referencias.annual_cee',side_effect=annual):
            row=resolve(day)
        self.assertEqual(row['reference'],ref)
        self.assertEqual(row['verified_by'],2)

    def test_legacy_annual_snapshot_is_not_promoted(self):
        day=dt.date(2027,3,19)
        data={'2026':{'validated':True,'checked':30,'agree':30,'rows':{
            day.isoformat():{'date':day.isoformat(),'candidates':['Lc 2, 41-51a'],
                            'url':'https://www.conferenciaepiscopal.es/calendar.pdf'}}}}
        with patch('evangelio_referencias.read_json',return_value=data):
            self.assertIsNone(annual_cee(day))


if __name__=='__main__':unittest.main()
