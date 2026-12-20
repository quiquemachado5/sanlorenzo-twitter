"""Importación prudente del calendario nacional CEE.

Extrae fechas, referencias bíblicas y rótulos litúrgicos; no copia el texto
bíblico ni el documento. Conserva los contextos de cada Misa y separa las
variantes. Los conflictos editoriales se registran sin promoverlos a datos
verificados. La validación exige dos instituciones independientes de la CEE.
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import subprocess
import tempfile
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from calendario import domingo_despues, pascua
from reserva_evangelios import load,save
from evangelio_referencias import common_passage

ROOT=Path(__file__).parent
OUTPUT=ROOT/'reserva'/'calendario-cee.json'
BASE='https://www.conferenciaepiscopal.es'
WEEKDAYS=['LUNES','MARTES','MIÉRCOLES','JUEVES','VIERNES','SÁBADO','DOMINGO']
DAY_HEADER=re.compile(r'^\s*[^0-9A-Za-zÁÉÍÓÚÑ]*?(\d{1,2})\s+(LUNES|MARTES|MIÉRCOLES|JUEVES|VIERNES|SÁBADO|DOMINGO)\b')
MARKED_HEADER=re.compile(r'^\s*(\d{1,2})\s+(?:0|⊕|✠|†)\s+([A-ZÁÉÍÓÚÑ])')
GOSPEL=re.compile(r'^\s*[-–•]\s*(Mt|Mc|Lc|Jn)\s+(\d+\s*,\s*\d+[a-z]?(?:\s*[-–—.,;]\s*\d+[a-z]?)*)(?=\s|\.|$)')
def advent(y): return domingo_despues(dt.date(y,11,26))
def safe_url(url):
    p=urllib.parse.urlparse(url)
    return p.scheme=='https' and p.hostname=='www.conferenciaepiscopal.es' and not p.username and not p.password
class Links(HTMLParser):
    def __init__(self):
        super().__init__();self.urls=[]
    def handle_starttag(self,tag,attrs):
        if tag=='a':
            href=dict(attrs).get('href')
            if href:self.urls.append(href)

def read(url,max_bytes):
    if not safe_url(url): raise ValueError('URL ajena a la CEE')
    req=urllib.request.Request(url,headers={'User-Agent':'SanLorenzoCalendar/1.0'})
    with urllib.request.urlopen(req,timeout=60) as r:
        if not safe_url(r.url): raise ValueError('Redirección ajena a la CEE')
        raw=r.read(max_bytes+1)
    if len(raw)>max_bytes: raise ValueError('Archivo demasiado grande')
    return raw

def discover(year):
    if year==2026:
        return BASE+'/wp-content/uploads/2026/11/Calendario%20Liturgico%202026-2027.pdf'
    url=BASE+f'/calendario-liturgico-pastoral-{year}-{year+1}/'
    p=Links();p.feed(read(url,2000000).decode('utf-8','replace'))
    matches=[]
    for href in p.urls:
        href=urllib.parse.urljoin(url,href)
        name=urllib.parse.unquote(urllib.parse.urlparse(href).path).lower()
        if safe_url(href) and name.endswith('.pdf') and 'calendario' in name and str(year) in name and str(year+1) in name:
            matches.append(href)
    matches=list(dict.fromkeys(matches))
    if len(matches)!=1: raise ValueError('No se pudo identificar una única edición oficial')
    return matches[0]

# Booklet published by the local cathedral explicitly lists all three cycles.
VIGIL_SOURCE = 'https://www.catedraldesevilla.es/wp-content/uploads/2024/03/Vigilia-Pascual-Espanol-1.pdf'
VIGIL_GOSPELS = {'A': 'Mt 28, 1-10', 'B': 'Mc 16, 1-7', 'C': 'Lc 24, 1-12'}
REFERENCE = r'(\d+\s*,\s*\d+[a-z]*(?:\s*[-–—.,;]\s*\d+[a-z]*)*)'
READING_GOSPEL = re.compile(r'^\s*(?:[-–•]\s*)?(Mt|Mc|Lc|Jn)\s+' + REFERENCE + r'(?=\s|\.|$)')
ALTERNATIVE_GOSPEL = re.compile(r'^\s*o bien[^:]*:\s*(Mt|Mc|Lc|Jn)\s+' + REFERENCE + r'(?=\s|\.|$)', re.I)


def _reference(match):
    return match[1] + ' ' + re.sub(r'\s+', '', match[2]).replace('–', '-').replace('—', '-').replace(',', ', ', 1)


def _mass_context(line, current, previous):
    text = line.strip().lower()
    if text == 'procesión:':
        return 'palm_procession'
    if text == 'misa:':
        return 'passion' if current == pascua(current.year) - dt.timedelta(days=7) else 'day'
    if text.startswith('celebración de la pasión del señor'):
        return 'passion'
    if not re.match(r'^(?:0\s+)?misa\b', text):
        return previous
    if 'crismal' in text:
        return 'chrism'
    if 'cena del señor' in text:
        return 'lord_supper'
    if 'vigilia pascual' in text:
        return 'easter_vigil'
    if 'medianoche' in text:
        return 'midnight'
    if 'aurora' in text:
        return 'dawn'
    if 'vigilia' in text or 'vespertina' in text:
        return 'evening'
    return 'day'


def _preferred_context(day):
    offset = (day - pascua(day.year)).days
    return {-7: 'passion', -3: 'lord_supper', -2: 'passion', -1: 'easter_vigil'}.get(offset, 'day')


def _finish_rows(rows):
    for key, row in rows.items():
        day = dt.date.fromisoformat(key)
        context = _preferred_context(day)
        selected = row['contexts'].get(context, {})
        row['selected_context'] = context
        row['preferred_candidates'] = list(selected.get('candidates', []))
        row['preferred_pages'] = list(selected.get('pages', []))
        # Never silently replace an internally inconsistent printed reference.
        # Keep the PDF evidence, block its promotion, and provide a separate
        # authoritative local source for the resolver to consult explicitly.
        if context == 'easter_vigil' and row['preferred_candidates']:
            cycle = {1: 'A', 2: 'B', 0: 'C'}[day.year % 3]
            expected = VIGIL_GOSPELS[cycle]
            if expected not in row['preferred_candidates']:
                row['validation_blocked'] = 'Evangelio de la Vigilia discordante con el ciclo dominical.'
                row['expected_reference'] = expected
                row['validation_source'] = VIGIL_SOURCE
                row['preferred_candidates'] = []
    return rows


def extract(text, year, url):
    # The CEE edition continues through 31 December of its ending civil year,
    # including the start of the following liturgical year. Stopping at Advent
    # discarded about five weeks of already published official material.
    first, last = advent(year), dt.date(year + 1, 12, 31)
    current, context, reading_active = None, 'day', False
    rows = {}
    for page, block in enumerate(text.split('\f'), 1):
        for line in block.splitlines():
            h, marked = DAY_HEADER.match(line), MARKED_HEADER.match(line)
            if h or marked:
                number = int((h or marked)[1])
                weekday_match = re.search(r'\b(' + '|'.join(WEEKDAYS) + r')\b', line)
                weekday = WEEKDAYS.index(weekday_match[1]) if weekday_match else None
                if current is None:
                    if first.day == number and weekday in (None, first.weekday()) and 'ADVIENTO' in line.upper():
                        current = first
                    else:
                        continue
                elif number != current.day or weekday not in (None, current.weekday()):
                    possible = [current + dt.timedelta(days=i) for i in range(1, 8)]
                    possible = [d for d in possible if d.day == number and weekday in (None, d.weekday())]
                    if len(possible) != 1:
                        # Continuing with the previous date would attach a new
                        # day's readings to the wrong date, so fail the import.
                        raise ValueError(f'Cabecera de fecha incoherente en página {page}: {line.strip()}')
                    if possible[0] > last:
                        return _finish_rows(rows)
                    current = possible[0]
                key = current.isoformat()
                row = rows.setdefault(key, {'date': key, 'candidates': [], 'url': url, 'pages': [], 'headings': [], 'contexts': {}})
                if line.strip() not in row['headings']:
                    row['headings'].append(line.strip())
                context, reading_active = 'day', False
                continue
            if current is None:
                continue
            stripped = line.strip()
            context = _mass_context(line, current, context)
            if re.match(r'^LECC\.?\s*:', stripped):
                reading_active = True
            elif stripped.startswith(('Liturgia de las Horas', 'Martirologio:', 'CALENDARIOS:')):
                reading_active = False
            if not reading_active:
                continue
            # Some real PDF dates omit list bullets; accept bare references only
            # inside a LECC block, never from commentary or calendar footnotes.
            match = READING_GOSPEL.match(line) or ALTERNATIVE_GOSPEL.match(line)
            if not match:
                continue
            effective = 'evening' if stripped.lower().startswith('o bien, para las misas vespertinas:') else context
            ref = _reference(match)
            row = rows[current.isoformat()]
            bucket = row['contexts'].setdefault(effective, {'candidates': [], 'pages': []})
            for target in (row, bucket):
                if ref not in target['candidates']:
                    target['candidates'].append(ref)
                if page not in target['pages']:
                    target['pages'].append(page)
    return _finish_rows(rows)


def _independent_reference(row):
    """Two independent institutions, never a previous CEE-derived consensus."""
    sources = {}
    groups = {
        'www.archisevillasiempreadelante.org': 'sevilla',
        'archisevillasiempreadelante.org': 'sevilla',
        'www.catedraldesevilla.es': 'sevilla',
        'www.dominicos.org': 'dominicos',
        'lecturasdeldia.org': 'lecturas',
        'www.lecturasdeldia.org': 'lecturas',
        'www.vaticannews.va': 'vatican',
        'www.vatican.va': 'vatican',
        'opusdei.org': 'opusdei',
    }
    for name, record in row.get('sources', {}).items():
        if not isinstance(record, dict) or name.upper().startswith('CEE'):
            continue
        host = urllib.parse.urlparse(record.get('url', '')).hostname
        group = groups.get(host)
        if group is None:
            continue
        reference = record.get('original_reference', record.get('reference'))
        if not reference:
            continue
        if group in sources and sources[group]['reference'] != reference:
            return None
        sources[group] = {'reference': reference}
    return common_passage(sources) if len(sources) >= 2 else None


def compare(rows, references):
    checked = agree = 0
    bad = []
    for key, record in references.items():
        row = rows.get(key, {})
        candidates = row.get('preferred_candidates', row.get('candidates', []))
        reference = _independent_reference(record)
        if not candidates or not reference:
            continue
        checked += 1
        if any(common_passage({'cee': {'reference': c}, 'daily': {'reference': reference}}) for c in candidates):
            agree += 1
        else:
            bad.append({'date': key, 'cee': candidates, 'daily': reference})
    return checked, agree, bad

def import_year(year):
    url=discover(year)
    pdf=read(url,40000000)
    if not pdf.startswith(b'%PDF'):raise ValueError('El archivo no es PDF')
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'calendario.pdf';path.write_bytes(pdf)
        text=subprocess.check_output(['pdftotext','-layout',str(path),'-'],timeout=90).decode('utf-8','replace')
    rows=extract(text,year,url)
    checked,agree,bad=compare(rows,load())
    expected=(dt.date(year+1,12,31)-advent(year)).days+1
    populated=sum(bool(r['candidates']) for r in rows.values())
    print('CEE',year,'fechas detectadas',len(rows),'/',expected,'con lecturas',populated,'contrastes',agree,'/',checked)
    print('Discrepancias',json.dumps(bad[:30],ensure_ascii=False))
    result={'year':year,'url':url,'sha256':hashlib.sha256(pdf).hexdigest(),
            'expected':expected,'detected':len(rows),'populated':populated,'checked':checked,'agree':agree,
            'disagreements':bad,'rows':rows,'schema_version':2,
            'comparison_method':'two_independent_institutions_excluding_cee',
            'blocked_dates':[key for key,row in rows.items() if row.get('validation_blocked')]}
    # Require a substantial cross-check before even exposing candidates as approved.
    result['validated']=len(rows)==expected and populated>=expected*.90 and checked>=25 and agree/checked>=.95
    for mismatch in bad:
        rows[mismatch['date']]['validation_blocked']='Discrepancia con dos instituciones independientes en la importación.'
        rows[mismatch['date']]['preferred_candidates']=[]
    result['blocked_dates']=[key for key,row in rows.items() if row.get('validation_blocked')]
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--year',type=int,required=True)
    parser.add_argument('--output',type=Path,default=OUTPUT)
    args=parser.parse_args()
    result=import_year(args.year)
    if not result['validated']:
        rejected=args.output.with_name(args.output.stem+'-rechazado.json')
        save({str(args.year):result},rejected)
        raise SystemExit('Extracción anual pendiente de validación; se conserva la edición anterior')
    data=load(args.output)
    data[str(args.year)]=result
    save(data,args.output)

if __name__=='__main__':main()

