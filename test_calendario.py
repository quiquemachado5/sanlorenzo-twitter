import unittest
from datetime import date, datetime, timedelta
from calendario import fechas, pascua


class Calendario(unittest.TestCase):
    def by_id(self, year, **kwargs):
        return {r["id"]: r for r in fechas(year, **kwargs)}

    def test_all_selected_celebrations_remain_unique(self):
        for year in range(2027, 2051):
            with self.subTest(year=year):
                rows = fechas(year)
                self.assertEqual(len(rows), 80)
                self.assertEqual(len({r["id"] for r in rows}), 80)
                self.assertEqual(len({r["hora"] for r in rows}), 80)
                self.assertTrue(all(len(r["texto"]) <= 280 for r in rows))

    def test_cee_2027_published_dates(self):
        # CEE: calendario-liturgico-pastoral-2026-2027 and jornadas/colectas2027.
        observed = {r["id"]: r["fecha"] for r in fechas(2027)}
        expected = {
            "bautismo": "2027-01-10", "palabra": "2027-01-24",
            "ceniza": "2027-02-10", "pascua": "2027-03-28",
            "anunciacion": "2027-04-05", "ascension": "2027-05-09",
            "pentecostes": "2027-05-16", "sacerdote": "2027-05-20",
            "trinidad": "2027-05-23", "corpus": "2027-05-30",
            "corazon": "2027-06-04", "domund": "2027-10-24",
            "diocesana": "2027-11-07", "cristo_rey": "2027-11-21",
            "adv1": "2027-11-28", "familia": "2027-12-26",
        }
        for key, value in expected.items():
            with self.subTest(celebration=key):
                self.assertEqual(observed[key], value)

    def test_transfers_explain_the_original_day(self):
        cases = [(2008, "jose", "2008-03-15"), (2023, "jose", "2023-03-20"),
                 (2024, "anunciacion", "2024-04-08"), (2027, "anunciacion", "2027-04-05"),
                 (2022, "juan_bautista", "2022-06-23")]
        for year, key, expected in cases:
            with self.subTest(year=year, celebration=key):
                row = self.by_id(year)[key]
                self.assertEqual(row["fecha"], expected)
                self.assertTrue(row["trasladada"])
                self.assertNotEqual(row["fecha"], row["fecha_original"])
                self.assertTrue(row["motivo_traslado"])

    def test_christmas_and_spanish_epiphany_sunday_edges(self):
        self.assertEqual(self.by_id(2022)["familia"]["fecha"], "2022-12-30")
        self.assertEqual(self.by_id(2019)["bautismo"]["fecha"], "2019-01-13")
        self.assertEqual(self.by_id(2018)["bautismo"]["fecha"], "2018-01-07")

    def test_annual_dispensation_is_not_assumed_forever(self):
        # Spanish2024 dispensation is explicitly supplied; it cannot bind2030.
        rows = self.by_id(2024, excepciones={"2024": {"inmaculada": "2024-12-08"}})
        self.assertEqual(rows["inmaculada"]["fecha"], "2024-12-08")
        self.assertEqual(rows["inmaculada"]["advertencias"], [])
        future = self.by_id(2030, excepciones={})["inmaculada"]
        self.assertEqual(future["fecha"], "2030-12-09")
        self.assertTrue(future["advertencias"])

    def test_bad_override_cannot_silently_change_the_wrong_year(self):
        invalid = [{"jose": "2028-03-19"}, {"unknown": "2027-03-19"},
                   {"jose": "2027-02-30"}, {"jose": "20270319"}, {"jose": False}]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                fechas(2027, excepciones={"2027": value})

    def test_explicit_omission_and_dense_override_slots(self):
        self.assertNotIn("jose", self.by_id(2027, excepciones={"2027": {"jose": None}}))
        overrides = {r["id"]: "2027-06-01" for r in fechas(2027)}
        rows = fechas(2027, excepciones={"2027": overrides})
        self.assertEqual(len({r["hora"] for r in rows}), 80)
        self.assertTrue(all(datetime.fromisoformat(r["hora"]).date() == date(2027, 6, 1) for r in rows))

    def test_daylight_saving_and_liturgical_traditions(self):
        rows = self.by_id(2027)
        self.assertEqual(datetime.fromisoformat(rows["maria"]["hora"]).utcoffset(), timedelta(hours=1))
        self.assertEqual(datetime.fromisoformat(rows["lorenzo"]["hora"]).utcoffset(), timedelta(hours=2))
        self.assertEqual(rows["corpus_sevilla"]["naturaleza"], "tradicion")
        self.assertEqual(rows["diocesana"]["naturaleza"], "jornada")

    def test_pascua(self):
        self.assertEqual(pascua(2028), date(2028, 4, 16))
        self.assertEqual(pascua(2038), date(2038, 4, 25))
        for year in (True, 2027.0, "2027", 1582, 10000):
            with self.subTest(year=year), self.assertRaises(ValueError):
                pascua(year)


if __name__ == "__main__":
    unittest.main()
