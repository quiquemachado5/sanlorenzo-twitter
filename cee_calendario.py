"""Importación prudente del calendario nacional CEE.

Solo extrae referencias bíblicas y fecha; no copia textos ni el documento.
Las referencias ambiguas no se promueven automáticamente a datos verificados.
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
from calendario import domingo_despues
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

def extract(text,year,url):
    first=advent(year);last=advent(year+1)-dt.timedelta(days=1)
    current=None; rows={}
    page=0
    for page,block in enumerate(text.split('\f'),1):
        for line in block.splitlines():
            h=DAY_HEADER.match(line)
            marked=MARKED_HEADER.match(line)
            if h or marked:
                number=int((h or marked)[1])
                weekday=WEEKDAYS.index(h[2]) if h else (6 if 'DOMINGO' in line.upper() else None)
                if current is None:
                    if first.day==number and weekday in (None,first.weekday()) and 'ADVIENTO' in line.upper():
                        current=first
                    else: continue
                elif number==current.day and weekday in (None,current.weekday()):
                    pass # Additional Mass on the same day.
                else:
                    # Resynchronise only within the next seven civil dates.
                    nxt=[current+dt.timedelta(days=i) for i in range(1,8)]
                    nxt=[d for d in nxt if d.day==number and weekday in (None,d.weekday())]
                    if len(nxt)!=1: continue
                    if nxt[0]>last: return rows
                    current=nxt[0]
                rows.setdefault(current.isoformat(),{'date':current.isoformat(),'candidates':[],'url':url,'pages':[]})
                continue
            if current is None: continue
            m=GOSPEL.match(line)
            if not m: continue
            ref=m[1]+' '+re.sub(r'\s+','',m[2]).replace('–','-').replace('—','-').replace(',',', ',1)
            row=rows[current.isoformat()]
            if ref not in row['candidates']: row['candidates'].append(ref)
            if page not in row['pages']:row['pages'].append(page)
    return rows

def compare(rows,references):
    checked=agree=0;bad=[]
    for key,ref in references.items():
        candidates=rows.get(key,{}).get('candidates',[])
        if not candidates or not ref.get('reference'):continue
        checked+=1
        if any(common_passage({'cee':{'reference':c},'daily':{'reference':ref['reference']}}) for c in candidates): agree+=1
        else:bad.append({'date':key,'cee':candidates,'daily':ref['reference']})
    return checked,agree,bad

def import_year(year):
    url=discover(year)
    pdf=read(url,40000000)
    if not pdf.startswith(b'%PDF'):raise ValueError('El archivo no es PDF')
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'calendario.pdf';path.write_bytes(pdf)
        text=subprocess.check_output(['pdftotext','-layout',str(path),'-'],timeout=90).decode('utf-8','replace')
    rows=extract(text,year,url)
    checked,agree,bad=compare(rows,load())
    expected=(advent(year+1)-advent(year)).days
    populated=sum(bool(r['candidates']) for r in rows.values())
    print('CEE',year,'fechas detectadas',len(rows),'/',expected,'con lecturas',populated,'contrastes',agree,'/',checked)
    print('Discrepancias',json.dumps(bad[:30],ensure_ascii=False))
    result={'year':year,'url':url,'sha256':hashlib.sha256(pdf).hexdigest(),
            'expected':expected,'detected':len(rows),'populated':populated,'checked':checked,'agree':agree,
            'disagreements':bad,'rows':rows}
    # Require a substantial cross-check before even exposing candidates as approved.
    result['validated']=len(rows)>=expected*.95 and populated>=expected*.90 and checked>=25 and agree/checked>=.95
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--year',type=int,required=True)
    parser.add_argument('--output',type=Path,default=OUTPUT)
    args=parser.parse_args()
    result=import_year(args.year)
    data=load(args.output)
    data[str(args.year)]=result
    save(data,args.output)
    if not result['validated']:raise SystemExit('Extracción anual pendiente de validación')

if __name__=='__main__':main()
