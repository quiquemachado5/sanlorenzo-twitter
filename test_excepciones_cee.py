"""Synthetic annual CEE fixtures: verify trust and precedence, not real decrees."""
import copy
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from calendario import fechas, domingo_despues

WEEKDAYS = ("LUNES", "MARTES", "MIÉRCOLES", "JUEVES", "VIERNES", "SÁBADO", "DOMINGO")
PDF = "https://www.conferenciaepiscopal.es/wp-content/uploads/2029/11/calendario-2029-2030.pdf"


def edition(year=2030, dates=None):
    start = domingo_despues(date(year - 1, 11, 26))
    end = date(year, 12, 31)
    rows = {}
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        rows[day.isoformat()] = {"date": str(day), "url": PDF, "pages": [offset + 1],
                                "preferred_pages": [offset + 1], "selected_context": "day",
                                "headings": [f"{day.day} {WEEKDAYS[day.weekday()]}. FERIA"]}
    for key, title in (dates or {}).items():
        day = date.fromisoformat(key)
        rows[key]["headings"] = [f"{day.day} 0 {WEEKDAYS[day.weekday()]}. {title}"]
    count = len(rows)
    return {"year": year - 1, "schema_version": 2, "validated": True,
            "comparison_method": "two_independent_institutions_excluding_cee",
            "checked": 30, "agree": 30, "expected": count, "detected": count, "populated": count,
            "rows": rows, "blocked_dates": [], "sha256": "a" * 64, "url": PDF}


class OfficialDateOverrides(unittest.TestCase):
    def run_calendar(self, data, year=2030, overrides=None):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "cee.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            return {row["id"]: row for row in fechas(year, excepciones=overrides or {}, cee_path=path)}

    def test_confirmed_sunday_december_eight_restores_spanish_date(self):
        data = {"2029": edition(dates={"2030-12-08": "INMACULADA CONCEPCIÓN DE LA"})}
        row = self.run_calendar(data)["inmaculada"]
        self.assertEqual(row["fecha"], "2030-12-08")
        self.assertFalse(row["trasladada"])
        self.assertEqual(row["advertencias"], [])
        self.assertEqual(row["fuente_fecha"]["url"], PDF)
        self.assertGreater(row["fuente_fecha"]["pagina_pdf"], 0)
        self.assertIn("#page=", row["fuente_fecha"]["url_pagina"])

    def test_confirmed_monday_december_nine_is_kept(self):
        data = {"2029": edition(dates={"2030-12-09": "INMACULADA CONCEPCIÓN DE LA BIENAVENTURADA VIRGEN MARÍA, solemnidad trasladada"})}
        row = self.run_calendar(data)["inmaculada"]
        self.assertEqual(row["fecha"], "2030-12-09")
        self.assertTrue(row["trasladada"])
        self.assertEqual(row["advertencias"], [])

    def test_ambiguous_official_dates_preserve_calculation_and_warn(self):
        title = "INMACULADA CONCEPCIÓN, solemnidad"
        data = {"2029": edition(dates={"2030-12-08": title, "2030-12-09": title})}
        row = self.run_calendar(data)["inmaculada"]
        self.assertEqual(row["fecha"], "2030-12-09")
        self.assertIsNone(row["fuente_fecha"])
        self.assertTrue(any("ambiguas" in message for message in row["advertencias"]))

    def test_incomplete_or_unvalidated_edition_cannot_override(self):
        base = edition(dates={"2030-12-08": "INMACULADA CONCEPCIÓN"})
        for field, value in (("schema_version", 1), ("validated", False), ("checked", 24),
                             ("agree", 28), ("populated", 0), ("detected", 1),
                             ("comparison_method", "circular_check"), ("sha256", "not-a-hash"),
                             ("url", "https://example.com/calendario.pdf")):
            with self.subTest(field=field):
                candidate = copy.deepcopy(base)
                candidate[field] = value
                row = self.run_calendar({"2029": candidate})["inmaculada"]
                self.assertEqual(row["fecha"], "2030-12-09")
                self.assertIsNone(row["fuente_fecha"])

    def test_footnotes_generic_marian_names_and_vigil_cannot_move_date(self):
        for heading in ("8 0 DOMINGO. SANTA MARÍA, MADRE DE DIOS",
                        "Nota: INMACULADA CONCEPCIÓN el 8 de diciembre",
                        "8 DOMINGO. II DOMINGO DE ADVIENTO. INMACULADA CONCEPCIÓN",
                        "8 DOMINGO. VIGILIA DE LA INMACULADA CONCEPCIÓN"):
            data = edition()
            data["rows"]["2030-12-08"]["headings"] = [heading]
            data["rows"]["2030-12-08"]["footnote"] = "8 DOMINGO. INMACULADA CONCEPCIÓN"
            with self.subTest(heading=heading):
                row = self.run_calendar({"2029": data})["inmaculada"]
                self.assertEqual(row["fecha"], "2030-12-09")
        data = edition(dates={"2030-12-08": "INMACULADA CONCEPCIÓN"})
        data["rows"]["2030-12-08"]["selected_context"] = "evening"
        self.assertIsNone(self.run_calendar({"2029": data})["inmaculada"]["fuente_fecha"])

    def test_manual_exception_and_omission_take_precedence(self):
        data = {"2029": edition(dates={"2030-12-08": "INMACULADA CONCEPCIÓN"})}
        row = self.run_calendar(data, overrides={"2030": {"inmaculada": "2030-12-10"}})["inmaculada"]
        self.assertEqual(row["fecha"], "2030-12-10")
        self.assertEqual(row["fuente_fecha"]["tipo"], "excepcion_usuario")
        self.assertEqual(row["advertencias"], [])
        omitted = self.run_calendar(data, overrides={"2030": {"inmaculada": None}})
        self.assertNotIn("inmaculada", omitted)

    def test_all_four_known_solemnities_and_windows(self):
        data = edition(dates={
            "2030-03-20": "SAN JOSÉ, ESPOSO DE LA BIENAVENTURADA VIRGEN MARÍA, solemnidad trasladada",
            "2030-04-08": "ANUNCIACIÓN DEL SEÑOR, solemnidad trasladada",
            "2030-06-23": "NATIVIDAD DE SAN JUAN BAUTISTA, solemnidad anticipada",
            "2030-12-08": "INMACULADA CONCEPCIÓN",
        })
        observed = self.run_calendar({"2029": data})
        for key, expected in (("jose", "2030-03-20"), ("anunciacion", "2030-04-08"),
                              ("juan_bautista", "2030-06-23"), ("inmaculada", "2030-12-08")):
            self.assertEqual(observed[key]["fecha"], expected)
            self.assertEqual(observed[key]["fuente_fecha"]["tipo"], "calendario_cee")
        out = edition(dates={"2030-03-21": "SAN JOSÉ, ESPOSO DE LA BIENAVENTURADA VIRGEN MARÍA"})
        self.assertEqual(self.run_calendar({"2029": out})["jose"]["fecha"], "2030-03-19")

    def test_wrong_weekday_or_blocked_row_cannot_override(self):
        for modification in ("weekday", "blocked", "wrong_date", "pages"):
            data = edition(dates={"2030-12-08": "INMACULADA CONCEPCIÓN"})
            row = data["rows"]["2030-12-08"]
            if modification == "weekday": row["headings"] = ["8 LUNES. INMACULADA CONCEPCIÓN"]
            if modification == "blocked": row["validation_blocked"] = "Datos discordantes"
            if modification == "wrong_date": row["date"] = "2030-12-09"
            if modification == "pages": row["pages"] = row["preferred_pages"] = []
            with self.subTest(modification=modification):
                self.assertIsNone(self.run_calendar({"2029": data})["inmaculada"]["fuente_fecha"])

    def test_annual_file_is_read_once_and_missing_file_uses_calculation(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "cee.json"
            path.write_text(json.dumps({"2029": edition(dates={"2030-12-08": "INMACULADA CONCEPCIÓN"})}))
            original = Path.read_text
            reads = []
            def read(file, *args, **kwargs):
                reads.append(file)
                return original(file, *args, **kwargs)
            with patch.object(Path, "read_text", autospec=True, side_effect=read):
                fechas(2030, excepciones={}, cee_path=path)
            self.assertEqual(reads.count(path), 1)
            absent = Path(directory) / "ausente.json"
            row = next(row for row in fechas(2030, excepciones={}, cee_path=absent) if row["id"] == "inmaculada")
            self.assertEqual(row["fecha"], "2030-12-09")


if __name__ == "__main__":
    unittest.main()
