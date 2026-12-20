"""Calendario editorial parroquial para España, con zona horaria de Sevilla.

Conserva las 80 efemérides elegidas, también cuando son recuerdos devocionales.
No sustituye al calendario litúrgico propio de la archidiócesis ni determina
las lecturas de la Misa. Las dispensas y decisiones locales se documentan por
año en excepciones.json; nunca se extrapola una dispensa a todos los años.
"""

from datetime import date, datetime, time, timedelta
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

ROOT = Path(__file__).parent
TZ = ZoneInfo("Europe/Madrid")
D = timedelta

DEVOCIONES = {"mes_maria", "mes_corazon", "auxiliadora", "angeles", "reyes", "esperanza"}
TRADICIONES = {"viernes_dolores", "sabado_pasion", "corpus_sevilla", "rocio", "nochebuena"}
JORNADAS = {"paz", "enfermo", "caridad", "domund", "diocesana", "palabra"}
CEE_WINDOWS = {
    "jose": ((3, 14), (3, 20)),
    "anunciacion": ((3, 25), (4, 9)),
    "juan_bautista": ((6, 23), (6, 24)),
    "inmaculada": ((12, 8), (12, 9)),
}
_WEEKDAYS = {name: index for index, name in enumerate(
    ("LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES", "SABADO", "DOMINGO"))}
_HEADING = re.compile(r"^(\d{1,2})\s+(?:[0⊕✠†+]\s+)?(LUNES|MARTES|MIERCOLES|JUEVES|VIERNES|SABADO|DOMINGO)\.\s+(.+)$")
_SOLEMNITY = r"(?:, SOLEMNIDAD(?: TRASLADADA| ANTICIPADA)?)?"
_TITLES = {
    "jose": re.compile(r"SAN JOSE, ESPOSO DE LA (?:BIENAVENTURADA(?: VIRGEN MARIA)?|VIRGEN MARIA)" + _SOLEMNITY),
    "anunciacion": re.compile(r"ANUNCIACION DEL SENOR" + _SOLEMNITY),
    "juan_bautista": re.compile(r"NATIVIDAD DE SAN JUAN BAUTISTA" + _SOLEMNITY),
    "inmaculada": re.compile(r"INMACULADA CONCEPCION(?: DE LA(?: BIENAVENTURADA(?: VIRGEN MARIA)?| VIRGEN MARIA)?)?" + _SOLEMNITY),
}


def _cee_heading_matches(key, heading, day):
    # Only the dated principal heading is evidence. A paragraph, footnote,
    # related Marian title or vigil description must not move a solemnity.
    if not isinstance(heading, str) or "\n" in heading or "\r" in heading:
        return False
    normalized = "".join(char for char in unicodedata.normalize("NFKD", heading.upper())
                         if not unicodedata.combining(char))
    normalized = " ".join(normalized.split()).rstrip(".")
    match = _HEADING.fullmatch(normalized)
    return bool(match and int(match[1]) == day.day and _WEEKDAYS[match[2]] == day.weekday()
                and _TITLES[key].fullmatch(match[3]))


def _cee_edition_valid(edition):
    if not isinstance(edition, dict) or edition.get("validated") is not True or edition.get("schema_version") != 2:
        return False
    if edition.get("comparison_method") != "two_independent_institutions_excluding_cee":
        return False
    year = edition.get("year")
    if isinstance(year, bool) or not isinstance(year, int) or not 1583 <= year <= 9998:
        return False
    metrics = [edition.get(name) for name in ("checked", "agree", "expected", "detected", "populated")]
    if any(isinstance(value, bool) or not isinstance(value, int) for value in metrics):
        return False
    checked, agree, expected, detected, populated = metrics
    rows = edition.get("rows")
    if not isinstance(rows, dict) or not 364 <= expected <= 400 or detected != len(rows):
        return False
    if not isinstance(edition.get("blocked_dates", []), list):
        return False
    if not (checked >= 25 and 0 <= agree <= checked and agree / checked >= .95
            and detected >= .95 * expected and .90 * expected <= populated <= detected):
        return False
    url = edition.get("url")
    if not isinstance(url, str):
        return False
    parsed = urlparse(url)
    if (parsed.scheme != "https" or parsed.hostname not in ("www.conferenciaepiscopal.es", "conferenciaepiscopal.es")
            or parsed.username or parsed.password or parsed.port is not None
            or not parsed.path.lower().endswith(".pdf") or parsed.fragment):
        return False
    return bool(re.fullmatch(r"[0-9a-f]{64}", edition.get("sha256", "")))


def _cee_dates(y, path):
    """Read the annual cache once; return only unambiguous dated headings."""
    matches = {key: {} for key in CEE_WINDOWS}
    warnings = {key: [] for key in CEE_WINDOWS}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("El calendario CEE no es un objeto")
    except FileNotFoundError:
        return {}, warnings
    except (OSError, ValueError):
        message = "No se pudo validar la copia del calendario CEE; se conserva la fecha calculada."
        return {}, {key: [message] for key in CEE_WINDOWS}
    for edition in data.values():
        try:
            valid = _cee_edition_valid(edition)
        except (ValueError, TypeError):
            valid = False
        if not valid:
            continue
        if y not in (edition["year"], edition["year"] + 1):
            continue
        for key, (start, end) in CEE_WINDOWS.items():
            lower, upper = date(y, *start), date(y, *end)
            for offset in range((upper - lower).days + 1):
                day = lower + D(days=offset)
                row = edition["rows"].get(day.isoformat(), {})
                if (not isinstance(row, dict) or row.get("date") != day.isoformat()
                        or row.get("url") != edition["url"] or row.get("validation_blocked")
                        or row.get("selected_context") != "day"
                        or day.isoformat() in edition.get("blocked_dates", [])):
                    continue
                headings = row.get("headings")
                pages = row.get("preferred_pages") or row.get("pages")
                if (not isinstance(headings, list) or not isinstance(pages, list) or not pages
                        or any(isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= 2000 for page in pages)):
                    continue
                found = [heading for heading in headings if _cee_heading_matches(key, heading, day)]
                if not found:
                    continue
                # Date uniqueness is evaluated across all validated annual editions.
                # Different pages or repeated headings for the same date agree.
                matches[key].setdefault(day, {
                    "tipo": "calendario_cee", "url": edition["url"],
                    "pagina_pdf": min(pages), "paginas_pdf": sorted(set(pages)),
                    "url_pagina": edition["url"] + "#page=" + str(min(pages)),
                    "edicion": edition.get("year"), "sha256": edition["sha256"],
                    "cabecera": found[0],
                })
    confirmed = {}
    for key, candidates in matches.items():
        if len(candidates) == 1:
            confirmed[key] = next(iter(candidates.items()))
        elif len(candidates) > 1:
            warnings[key].append("El calendario CEE ofrece fechas de celebración ambiguas; se conserva la fecha calculada.")
    return confirmed, warnings


def _year(y):
    if isinstance(y, bool) or not isinstance(y, int) or not 1583 <= y <= 9999:
        raise ValueError("El año debe ser un entero del calendario gregoriano entre 1583 y 9999")


def pascua(y):
    """Domingo de Pascua por el cómputo gregoriano de Meeus/Jones/Butcher."""
    _year(y)
    a = y % 19
    b, c = divmod(y, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    n = h + l - 7 * m + 114
    return date(y, n // 31, n % 31 + 1)


def domingo_despues(day):
    """Primer domingo estrictamente posterior, incluso si day es domingo."""
    return day + D(days=(6 - day.weekday()) % 7 or 7)


def _overrides(y, rows, excepciones):
    if excepciones is None:
        excepciones = json.loads((ROOT / "excepciones.json").read_text(encoding="utf-8"))
    if not isinstance(excepciones, dict):
        raise ValueError("excepciones.json debe contener un objeto por año")
    entries = excepciones.get(str(y), {})
    if not isinstance(entries, dict):
        raise ValueError(f"Las excepciones de {y} deben ser un objeto")
    valid_ids = {row["id"] for row in rows}
    if set(entries) - valid_ids:
        raise ValueError(f"Identificadores de excepción desconocidos: {sorted(set(entries) - valid_ids)}")
    result = {}
    for key, raw in entries.items():
        if raw is None:
            result[key] = None
            continue
        if not isinstance(raw, str):
            raise ValueError(f"Fecha de excepción inválida para {key}")
        try:
            day = date.fromisoformat(raw)
        except ValueError as exc:
            raise ValueError(f"Fecha de excepción inválida para {key}: {raw}") from exc
        if raw != day.isoformat() or day.year != y:
            raise ValueError(f"La excepción de {key} debe ser una fecha ISO del año {y}")
        result[key] = day
    return result


def _kind(key):
    if key in DEVOCIONES:
        return "devocion"
    if key in TRADICIONES:
        return "tradicion"
    if key in JORNADAS:
        return "jornada"
    return "celebracion"


def _slot(day, index):
    # Los cuatro primeros horarios se mantienen. Los siguientes son únicos,
    # incluso si una excepción reúne muchas efemérides en una misma fecha.
    if index < 4:
        value = time((9, 12, 18, 20)[index])
    else:
        value = time(21 + (index - 4) // 60, (index - 4) % 60)
    return datetime.combine(day, value, TZ).isoformat()


def fechas(y, *, excepciones=None, cee_path=None):
    """Genera las publicaciones de un año y explica los traslados aplicados.

    excepciones acepta el mismo objeto por años que excepciones.json.
    Una fecha sustituye el día calculado; null omite expresamente esa entrada.
    """
    _year(y)
    p = pascua(y)
    adv = domingo_despues(date(y, 11, 26))
    baut = domingo_despues(date(y, 1, 6))  # Epifanía fija el 6 de enero en España.
    nav = date(y, 12, 25)
    rows = json.loads((ROOT / "celebraciones.json").read_text(encoding="utf-8"))
    if not isinstance(rows, list) or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("El calendario debe contener identificadores únicos")
    overrides = _overrides(y, rows, excepciones)
    official_dates, official_warnings = _cee_dates(y, cee_path or ROOT / "reserva" / "calendario-cee.json")
    custom = {
        "bautismo": baut,
        "palabra": baut + D(days=14),
        "cristo_rey": adv - D(days=7),
        "adv1": adv,
        "adv2": adv + D(days=7),
        "adv3": adv + D(days=14),
        "adv4": adv + D(days=21),
        "familia": date(y, 12, 30) if nav.weekday() == 6 else domingo_despues(nav),
        "domund": date(y, 10, 31) - D(days=(date(y, 10, 31).weekday() - 6) % 7 + 7),
        "diocesana": adv - D(days=21),  # Domingo XXXII del tiempo ordinario.
    }
    entries = []
    for row in rows:
        rule, key = row["regla"], row["id"]
        if isinstance(rule, list):
            day = date(y, *rule)
        elif isinstance(rule, int) and not isinstance(rule, bool):
            day = p + D(days=rule)
        elif isinstance(rule, str) and rule in custom:
            day = custom[rule]
        else:
            raise ValueError(f"Regla de calendario desconocida para {key}: {rule!r}")
        original, reason, warnings, date_source = day, None, [], None
        if key == "jose":
            if p - D(days=7) <= day < p:
                day = p - D(days=8)
                reason = "San José coincide con Semana Santa: sábado anterior al Domingo de Ramos."
            elif day.weekday() == 6:
                day += D(days=1)
                reason = "San José coincide con domingo de Cuaresma: lunes siguiente."
        if key == "anunciacion":
            if p - D(days=7) <= day <= p + D(days=7):
                day = p + D(days=8)
                reason = "Anunciación impedida por Semana Santa u Octava de Pascua: lunes posterior a la Octava."
            elif day.weekday() == 6:
                day += D(days=1)
                reason = "Anunciación coincide con domingo de Cuaresma: lunes siguiente."
        if key == "juan_bautista" and day == p + D(days=68):
            day -= D(days=1)
            reason = "Coincidencia con el Sagrado Corazón: Natividad de san Juan Bautista anticipada al 23 de junio."
        if key == "inmaculada" and day.weekday() == 6:
            day += D(days=1)
            reason = "Regla universal por coincidencia con domingo de Adviento."
            warnings.append("Confirmar la dispensa española de este año en el calendario oficial; no se presume una dispensa futura.")
        if key in official_dates:
            day, date_source = official_dates[key]
            reason = "Fecha de celebración confirmada en el calendario anual de la CEE." if day != original else None
            warnings = []
        warnings.extend(official_warnings.get(key, []))
        if key in overrides:
            if overrides[key] is None:
                continue
            day = overrides[key]
            reason = "Excepción explícita del año en excepciones.json."
            warnings = []
            date_source = {"tipo": "excepcion_usuario", "archivo": "excepciones.json"}
        if key == "rocio":
            warnings.append("Recuerdo de la romería el domingo de Pentecostés; no fija horarios ni día de salida de la procesión.")
        if key == "corpus_sevilla":
            warnings.append("Jueves tradicional sevillano; la fecha del Corpus del calendario nacional se conserva por separado.")
        entries.append((day, row, original, reason, warnings, date_source))

    result, counts = [], {}
    for day, row, original, reason, warnings, date_source in sorted(entries, key=lambda x: (x[0], x[1]["prioridad"], x[1]["id"])):
        index = counts.get(day, 0)
        counts[day] = index + 1
        name, reflection = row["nombre"], row["reflexion"]
        text = (
            f"{name} | {y}\n\n{reflection}",
            f"{name} · {y}\n\n{reflection}\n\nUnidos en la oración.",
            f"{name} ({y})\n\n{reflection}\n\nParroquia de San Lorenzo Mártir.",
        )[y % 3]
        result.append({
            "id": row["id"], "fecha": day.isoformat(), "hora": _slot(day, index),
            "texto": text, "fecha_original": original.isoformat(),
            "trasladada": day != original, "motivo_traslado": reason,
            "naturaleza": _kind(row["id"]), "advertencias": warnings,
            "fuente_fecha": date_source,
        })
    return result


if __name__ == "__main__":
    import sys
    print(json.dumps(fechas(int(sys.argv[1]) if len(sys.argv) > 1 else datetime.now(TZ).year), ensure_ascii=False, indent=2))
