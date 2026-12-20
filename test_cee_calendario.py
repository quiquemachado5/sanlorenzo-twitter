"""Synthetic layouts exercise the observed CEE PDF structure without copying it."""
import datetime as dt
import unittest
from cee_calendario import advent, compare, extract, WEEKDAYS

URL = 'https://www.conferenciaepiscopal.es/example/calendar.pdf'


def prefix(day, year=2026):
    start = advent(year)
    lines = [f'{start.day} 0 I DOMINGO DE ADVIENTO']
    current = start + dt.timedelta(days=1)
    while current < day:
        lines.append(f'{current.day} {WEEKDAYS[current.weekday()]}')
        current += dt.timedelta(days=1)
    return '\n'.join(lines) + '\n'


class CalendarPdf(unittest.TestCase):
    def test_selects_passion_not_palm_procession(self):
        day = dt.date(2027, 3, 21)
        data = prefix(day) + '''21 0 DOMINGO DE RAMOS
Misa del Domingo (rojo).
LECC.: vol. I (B).
Procesión:
- Mc 11, 1-10. Entrada.
o bien: Jn 12, 12-16. Entrada.
Misa:
- Mc 14, 1 — 15, 47. Pasión.
'''
        row = extract(data, 2026, URL)[day.isoformat()]
        self.assertEqual(row['preferred_candidates'], ['Mc 14, 1-15,47'])
        self.assertEqual(row['selected_context'], 'passion')
        self.assertEqual(row['contexts']['palm_procession']['candidates'], ['Mc 11, 1-10', 'Jn 12, 12-16'])

    def test_distinguishes_chrism_and_lords_supper(self):
        day = dt.date(2027, 3, 25)
        data = prefix(day) + '''25 JUEVES. Hasta la Hora Nona:
Misa crismal (blanco).
LECC.: vol. II.
- Lc 4, 16-21.
Liturgia de las Horas: oficio.
25 JUEVES. Después de la Hora Nona:
Misa vespertina de la Cena del Señor (blanco).
LECC.: vol. I (B).
- Jn 13, 1-15.
'''
        row = extract(data, 2026, URL)[day.isoformat()]
        self.assertEqual(row['preferred_candidates'], ['Jn 13, 1-15'])
        self.assertEqual(row['contexts']['chrism']['candidates'], ['Lc 4, 16-21'])

    def test_does_not_promote_inconsistent_vigil_printed_in_pdf(self):
        day = dt.date(2027, 3, 27)
        data = prefix(day) + '''27 SÁBADO. En la noche:
Misa de la Vigilia pascual (blanco).
LECC.: vol. I (B).
- Mt 28, 1-10.
'''
        row = extract(data, 2026, URL)[day.isoformat()]
        self.assertEqual(row['candidates'], ['Mt 28, 1-10'])
        self.assertEqual(row['preferred_candidates'], [])
        self.assertEqual(row['expected_reference'], 'Mc 16, 1-7')
        self.assertTrue(row['validation_blocked'])

    def test_vigil_reference_correct_for_cycle_remains_eligible(self):
        day = dt.date(2027, 3, 27)
        data = prefix(day) + '''27 SÁBADO. En la noche:
Misa de la Vigilia pascual (blanco).
LECC.: vol. I (B).
- Mc 16, 1-7.
'''
        row = extract(data, 2026, URL)[day.isoformat()]
        self.assertEqual(row['preferred_candidates'], ['Mc 16, 1-7'])
        self.assertNotIn('validation_blocked', row)

    def test_christmas_mass_contexts_are_separate(self):
        day = dt.date(2026, 12, 25)
        data = prefix(day) + '''25 VIERNES. Misa a medianoche:
Misa de medianoche (blanco).
LECC.: vol. I.
- Lc 2, 1-14.
Misa a la aurora:
Misa de la aurora (blanco).
LECC.: vol. I.
- Lc 2, 15-20.
0 Misa del día:
Misa del día (blanco).
LECC.: vol. I.
- Jn 1, 1-18.
'''
        row = extract(data, 2026, URL)[day.isoformat()]
        self.assertEqual(row['preferred_candidates'], ['Jn 1, 1-18'])
        self.assertEqual(set(row['contexts']), {'day', 'dawn', 'midnight'})

    def test_reads_after_next_advent_in_same_official_edition(self):
        day = dt.date(2027, 12, 31)
        data = prefix(day) + '''31 VIERNES
Misa del día.
LECC.: vol. II.
- Jn 1, 1-18.
'''
        rows = extract(data, 2026, URL)
        self.assertEqual(len(rows), 398)
        self.assertEqual(rows[day.isoformat()]['preferred_candidates'], ['Jn 1, 1-18'])

    def test_undashed_and_alternative_readings_only_inside_lectionary(self):
        day = dt.date(2027, 3, 19)
        data = prefix(day) + '''19 0 VIERNES. SAN JOSÉ
Mt 99, 1-2. No es una lectura.
Misa del día.
LECC: vol. IV.
Mt 1, 16. 18-21. 24a.
o bien: Lc 2, 41-51a.
Liturgia de las Horas: oficio.
Lc 99, 1-2. No es una lectura.
'''
        row = extract(data, 2026, URL)[day.isoformat()]
        self.assertEqual(row['preferred_candidates'], ['Mt 1, 16.18-21.24a', 'Lc 2, 41-51a'])

    def test_invalid_weekday_cannot_attach_reading_to_previous_day(self):
        data = '29 0 I DOMINGO DE ADVIENTO\n30 MARTES\nLECC.: vol. II.\n- Mt 1, 1-2.'
        with self.assertRaises(ValueError):
            extract(data, 2026, URL)

    def test_annual_validation_excludes_cee_and_same_host_duplicates(self):
        key, reference = '2027-01-01', 'Lc 2, 16-21'
        rows = {key: {'preferred_candidates': [reference]}}
        data = {key: {'reference': reference, 'sources': {
            'CEE': {'reference': reference, 'url': 'https://www.conferenciaepiscopal.es/calendar.pdf'},
            'Dominicos': {'reference': reference, 'url': 'https://www.dominicos.org/a/'},
            'Dominicos copia': {'reference': reference, 'url': 'https://www.dominicos.org/b/'},
        }}}
        self.assertEqual(compare(rows, data), (0, 0, []))
        data[key]['sources']['Lecturas'] = {'reference': reference, 'url': 'https://lecturasdeldia.org/a/'}
        self.assertEqual(compare(rows, data), (1, 1, []))

    def test_annual_validation_uses_original_source_reference(self):
        key, reference = '2027-01-01', 'Lc 2, 16-21'
        rows = {key: {'preferred_candidates': [reference]}}
        data = {key: {'reference': reference, 'sources': {
            'Dominicos': {'reference': reference, 'url': 'https://www.dominicos.org/a/'},
            'Lecturas': {'reference': reference, 'original_reference': 'Mt 2, 1-12', 'url': 'https://lecturasdeldia.org/a/'},
        }}}
        self.assertEqual(compare(rows, data), (0, 0, []))


if __name__ == '__main__':
    unittest.main()
