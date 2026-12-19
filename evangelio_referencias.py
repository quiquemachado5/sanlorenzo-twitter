"""Diagnóstico y reserva de referencias. Nunca publica en redes."""
import datetime as dt
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
import time
import urllib.request
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo
from collections import Counter

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta = {}
        self.parts = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'meta':
            self.meta[a.get('property', a.get('name', ''))] = a.get('content', '')
        if tag in ('p','h1','h2','h3','h4','br','div'):
            self.parts.append('\n')
    def handle_data(self, data):
        self.parts.append(data)

def allowed_redirect(url,final):
    a,b=urllib.parse.urlparse(url),urllib.parse.urlparse(final)
    if a.hostname!=b.hostname or b.scheme!='https': return False
    if a.path.rstrip('/')==b.path.rstrip('/'): return True
    if a.hostname!='www.dominicos.org': return False
    pattern=r'/predicacion/(?:evangelio-del-dia|homilia)/(\d{1,2})-(\d{1,2})-(\d{4})/?'
    m,n=re.fullmatch(pattern,a.path),re.fullmatch(pattern,b.path)
    return bool(m and n and tuple(map(int,m.groups()))==tuple(map(int,n.groups())))

def fetch(url):
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={'User-Agent':'SanLorenzoCalendar/1.0'})
            with urllib.request.urlopen(req, timeout=15) as r:
                if not allowed_redirect(url,r.url):
                    raise ValueError('Redirección a otra página: '+r.url)
                p=Page()
                p.feed(r.read(3000000).decode('utf-8','replace'))
                return p
        except HTTPError as e:
            if e.code in (400,401,403,404,410) or attempt: raise
            time.sleep(1)
        except Exception:
            if attempt: raise
            time.sleep(1)

BOOKS={'mateo':'Mt','marcos':'Mc','lucas':'Lc','juan':'Jn'}
def citation(text):
    m=re.search(r'evangelio\s+según\s+san\s+(Mateo|Marcos|Lucas|Juan)\s*\(?\s*(\d+\s*,\s*\d+[a-z]?(?:\s*[-–.,]\s*\d+[a-z]?)*)(?:\s*\))?',text,re.I)
    if not m:
        m=re.search(r'evangelio\s+según\s+(?:san\s+)?(Mateo|Marcos|Lucas|Juan)\s*[\n\r ]*(?:\(\s*)?(\d+\s*[,:\u002c]\s*\d+[a-z]?(?:\s*[-–.,]\s*\d+[a-z]?)*)(?:\s*\))?',text,re.I)
    if not m: raise ValueError('No se encontró referencia')
    return normalize(BOOKS[m[1].lower()],m[2])

def normalize(book,ref):
    ref=re.sub(r'\s+','',ref).replace('–','-').replace(':',',')
    if not re.fullmatch(r'\d+,\d+[a-z]?(?:[-.,;]\d+[a-z]?)*',ref):
        raise ValueError('Referencia no reconocida')
    return book+' '+ref.replace(',',', ',1)

def urls(day):
    return {
        'Sevilla': 'https://www.archisevillasiempreadelante.org/palabraviva-'+day.strftime('%d-%m-%y')+'/',
        'Dominicos':'https://www.dominicos.org/predicacion/evangelio-del-dia/'+day.strftime('%d-%m-%Y')+'/',
        'Lecturas del Día':'https://lecturasdeldia.org/'+day.strftime('%Y/%m/%d')+'/',
        'Vatican News':'https://www.vaticannews.va/es/evangelio-de-hoy/'+day.strftime('%Y/%m/%d')+'.html',
        'Opus Dei':'https://opusdei.org/es-es/gospel/'+day.isoformat()+'/'
    }

# Calendar-specific decisions documented in the CEE lectionary.
# 24 December: morning Mass, not Christmas vigil or midnight Mass.
# 7 January: only on weekdays after Epiphany, not the Baptism of the Lord.
def official_reference(day):
    if (day.month,day.day)==(12,24):
        return 'Lc 1, 67-79','https://www.conferenciaepiscopal.es/evangelio/24-de-diciembre-misa-de-la-manana/'
    if (day.month,day.day)==(1,7) and day.weekday()!=6:
        return 'Mt 4, 12-17.23-25','https://www.conferenciaepiscopal.es/evangelio/7-de-enero/'
    if day==dt.date(2027,1,26):
        return 'Mc 3, 31-35','https://www.conferenciaepiscopal.es/evangelio/martes-de-la-iii-semana-del-tiempo-ordinario/'
    return None

def common_passage(found):
    refs={v['reference'] for v in found.values()}
    if len(found)<2: return None
    if len(refs)==1: return next(iter(refs))
    stripped={re.sub(r'(?<=\d)[abcf](?=[\s.,;\-]|$)','',ref) for ref in refs}
    if len(stripped)!=1: return None
    # Compare suffixes by token position, not verse number.
    def limits(ref):
        return {i:m[2] for i,m in enumerate(re.finditer(r'(\d+)([abcf]?)',ref)) if m[2]}
    variants=[limits(ref) for ref in refs]
    for ref in sorted(refs,key=lambda r:(len(r),r),reverse=True):
        candidate=limits(ref)
        if all(all(candidate.get(i)==v for i,v in other.items()) for other in variants):
            return ref
    return None

def sevilla_quote(body,expected):
    """Only choose a short, literal phrase inside a clearly delimited Gospel."""
    starts=list(re.finditer(r'Lectura del santo Evangelio según san (Mateo|Marcos|Lucas|Juan)\s*\(\s*([^)]+)\)',body,re.I))
    for start in starts:
        try:
            if normalize(BOOKS[start[1].lower()],start[2])!=expected: continue
        except ValueError: continue
        tail=body[start.end():]
        end=re.search(r'\b(?:Palabra del Señor|Comentario|Post relacionados)\b',tail,re.I)
        if not end or end.start()>18000: continue
        passage=tail[:end.start()]
        candidates=[]
        for m in re.finditer(r'«([^«»]+)»|“([^“”]+)”',passage):
            phrase=(m[1] or m[2]).strip()
            if 20<=len(phrase)<=110 and 4<=len(phrase.split())<=20 and not any(x in phrase for x in ('http','#','<','>')):
                candidates.append(phrase)
        if candidates: return min(candidates,key=lambda x:(abs(len(x)-78),x))
    return None

def source_record(name,url,day):
    p=fetch(url)
    body=' '.join(''.join(p.parts).split())
    if name=='Lecturas del Día':
        stamp=re.search(r'(?<!\d)0?'+str(day.day)+r'/0?'+str(day.month)+r'/'+str(day.year)+r'(?!\d)',body)
        if not stamp: raise ValueError('Fecha no confirmada')
        m=re.search(r'\bEvangelio\s+(Mt|Mc|Lc|Jn)\s+(\d+\s*,\s*\d+[a-z]?(?:\s*[-–.,]\s*\d+[a-z]?)*)(?=\s|▼|$)',body)
        if not m: raise ValueError('Sección Evangelio no encontrada')
        ref=normalize(m[1],m[2])
    elif name=='Vatican News':
        # Only the heading and immediately following reading, never the commentary.
        m=re.search(r'Evangelio del Día\s+(?:Lectura del santo evangelio según san\s+)?(Mateo|Marcos|Lucas|Juan)\s*\(?\s*(\d+\s*,\s*\d+[a-z]?(?:\s*[-–.,]\s*\d+[a-z]?)*)(?=\s|\)|$)',body,re.I)
        if not m: raise ValueError('Encabezado de Evangelio no encontrado')
        ref=normalize(BOOKS[m[1].lower()],m[2])
    elif name=='Opus Dei':
        if not re.search(r'(?<!\d)0?'+str(day.day)+r'/0?'+str(day.month)+r'/'+str(day.year)+r'(?!\d)',body):
            raise ValueError('Fecha no confirmada')
        m=re.search(r'\bEvangelio\s*\(\s*(Mt|Mc|Lc|Jn)\s+(\d+\s*,\s*\d+[a-z]?(?:\s*[-–.,]\s*\d+[a-z]?)*?)\s*\)',body)
        if not m: raise ValueError('Sección Evangelio no encontrada')
        ref=normalize(m[1],m[2])
    else:
        ref=citation(p.meta.get('og:description','')+'\n'+''.join(p.parts))
    record={'reference':ref,'url':url,'image':p.meta.get('og:image') if name=='Sevilla' else None}
    if name=='Sevilla':
        quote=sevilla_quote(body,ref)
        if quote: record['quote']=quote
    return record

def annual_cee(day):
    path=Path(__file__).parent/'reserva'/'calendario-cee.json'
    if not path.exists():return None
    data=json.loads(path.read_text(encoding='utf-8'))
    for year in data.values():
        if not year.get('validated') or year.get('checked',0)<25 or year.get('agree',0)/year['checked']<.95:continue
        row=year.get('rows',{}).get(day.isoformat(),{})
        candidates=row.get('candidates',[])
        if row.get('date')!=day.isoformat() or len(candidates)!=1:continue
        return {'reference':candidates[0],'url':row['url'],'image':None,
                'calendar_sha256':year['sha256'],'pages':row.get('pages',[])}
    return None

def resolve(day):
    found={}
    today=dt.datetime.now(ZoneInfo('Europe/Madrid')).date()
    candidates=urls(day)
    # Avoid requesting the daily site far in advance when articles are not yet published.
    if day>today+dt.timedelta(days=1): candidates.pop('Sevilla')
    def collect(items):
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs={name:pool.submit(source_record,name,url,day) for name,url in items}
            for name,job in jobs.items():
                try: found[name]=job.result()
                except Exception as e: print(name,day,type(e).__name__,str(e),file=sys.stderr)
    collect([(k,v) for k,v in candidates.items() if k in ('Sevilla','Dominicos','Lecturas del Día')])
    annual=annual_cee(day)
    if annual: found['CEE (calendario anual)']=annual
    decision=official_reference(day)
    if decision:
        ref,url=decision
        found['CEE (regla fija)']={'reference':ref,'url':url,'image':None}
    votes=Counter(v['reference'] for v in found.values())
    if len(votes)!=1 or not votes or max(votes.values())<2:
        collect([(k,v) for k,v in candidates.items() if k in ('Vatican News','Opus Dei')])
        votes=Counter(v['reference'] for v in found.values())
    if decision:
        ref=decision[0]
        if votes[ref]<2: raise ValueError('No se pudo contrastar la regla CEE: '+str(found))
    elif annual:
        # The Spanish national lectionary resolves differences between generic
        # sources, but not a genuine discrepancy with a local Sevilla reading.
        ref=annual['reference']
        local=found.get('Sevilla')
        if local and not common_passage({'cee':annual,'local':local}):
            raise ValueError('Discrepancia entre calendario nacional y Sevilla')
        matching={k:v for k,v in found.items() if k!='CEE (calendario anual)' and common_passage({'cee':annual,k:v})}
        if not matching: raise ValueError('No se pudo contrastar la referencia anual CEE')
        ref=common_passage(dict(matching,cee=annual))
        if not ref:raise ValueError('Límites de lectura incompatibles')
    else:
        ref=common_passage(found)
        if not ref: raise ValueError('Sin consenso: '+str(found))
    selected={}
    for k,v in found.items():
        if v['reference']==ref:
            selected[k]=v
        elif not decision and common_passage({k:v,'canonical':{'reference':ref}})==ref:
            selected[k]=dict(v,original_reference=v['reference'],reference=ref)
    # A fixed CEE rule and the annual PDF are one institution, not independent votes.
    if 'CEE (regla fija)' in selected and 'CEE (calendario anual)' in selected:
        selected.pop('CEE (calendario anual)')
    if len(selected)<2: raise ValueError('No hay dos fuentes independientes')
    return {'date':day.isoformat(),'reference':ref,'sources':selected,'disagreements':{k:v for k,v in found.items() if k not in selected},'image':selected.get('Sevilla',{}).get('image'),'sevilla_quote':selected.get('Sevilla',{}).get('quote'),'verified_by':len(selected)}

def main():
    start=dt.date.fromisoformat(sys.argv[1]) if len(sys.argv)>1 else dt.datetime.now(ZoneInfo('Europe/Madrid')).date()
    days=int(sys.argv[2]) if len(sys.argv)>2 else 1
    result=[]
    failed=[]
    for i in range(days):
        day=start+dt.timedelta(days=i)
        try:
            row=resolve(day)
            result.append(row)
            print(json.dumps(row,ensure_ascii=False),flush=True)
        except Exception as e:
            failed.append(str(day))
            print('FAIL',day,str(e),flush=True)
    Path('referencias-verificadas.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    if failed: raise SystemExit('Fechas sin consenso: '+', '.join(failed))

if __name__=='__main__': main()
