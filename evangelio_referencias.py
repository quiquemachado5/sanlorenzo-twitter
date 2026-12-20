"""Diagnóstico y reserva de referencias. Nunca publica en redes."""
import datetime as dt
import json
import re
import sys
import warnings
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
import time
import urllib.request
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo
from collections import Counter
from referencias_biblicas import canonical_reference
from almacenamiento import read_json
from calendario import pascua

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta = {}
        self.parts = []
        self.ignored = 0
    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'noscript', 'template'):
            self.ignored += 1
        if self.ignored:
            return
        a = dict(attrs)
        if tag == 'meta':
            self.meta[a.get('property', a.get('name', ''))] = a.get('content', '')
        if tag in ('p','h1','h2','h3','h4','br','div'):
            self.parts.append('\n')
    def handle_data(self, data):
        if not self.ignored:
            self.parts.append(data)
    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'noscript', 'template') and self.ignored:
            self.ignored -= 1
        if not self.ignored and tag in ('p','h1','h2','h3','h4','div','section','article'):
            self.parts.append('\n')

def allowed_redirect(url,final):
    a,b=urllib.parse.urlparse(url),urllib.parse.urlparse(final)
    if a.hostname!=b.hostname or b.scheme!='https' or b.username or b.password: return False
    try:
        if b.port not in (None,443): return False
    except ValueError:
        return False
    if a.path.rstrip('/')==b.path.rstrip('/'): return True
    if a.hostname!='www.dominicos.org': return False
    pattern=r'/predicacion/(?:evangelio-del-dia|homilia)/(\d{1,2})-(\d{1,2})-(\d{4})/?'
    m,n=re.fullmatch(pattern,a.path),re.fullmatch(pattern,b.path)
    return bool(m and n and tuple(map(int,m.groups()))==tuple(map(int,n.groups())))

class RestrictedRedirect(urllib.request.HTTPRedirectHandler):
    """Reject an unrelated destination before issuing the redirected request."""
    def __init__(self, original, allowed):
        self.original, self.allowed = original, allowed
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.allowed(self.original,newurl):
            raise ValueError('Redirección no autorizada')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def open_checked(url, allowed=allowed_redirect, timeout=15):
    if not allowed(url,url): raise ValueError('URL no autorizada')
    req=urllib.request.Request(url,headers={'User-Agent':'SanLorenzoCalendar/2.0'})
    return urllib.request.build_opener(RestrictedRedirect(url,allowed)).open(req,timeout=timeout)

def fetch(url):
    for attempt in range(2):
        try:
            with open_checked(url) as r:
                if not allowed_redirect(url,r.url):
                    raise ValueError('Redirección a otra página: '+r.url)
                raw=r.read(3_000_001)
                if len(raw)>3_000_000: raise ValueError('Página demasiado grande')
                if r.headers.get_content_type() not in ('text/html','application/xhtml+xml'):
                    raise ValueError('La fuente no devolvió HTML')
                p=Page()
                p.feed(raw.decode('utf-8','replace'))
                p.close()
                return p
        except HTTPError as e:
            if e.code in (400,401,403,404,410) or attempt: raise
            time.sleep(1)
        except Exception:
            if attempt: raise
            time.sleep(1)

BOOKS={'mateo':'Mt','marcos':'Mc','lucas':'Lc','juan':'Jn'}
REF_PATTERN=r'\d+\s*[,\u003a]\s*\d+[a-f]{0,2}(?:\s*[-–—.,;]\s*\d+[a-f]{0,2})*'
def citation(text):
    m=re.search(r'(?:evangelio(?:\s+del\s+día)?|pasión\s+de\s+nuestro\s+señor\s+jesucristo)\s+según\s+(?:san\s+)?(Mateo|Marcos|Lucas|Juan)\s*\(?\s*('+REF_PATTERN+r')',text,re.I)
    if not m: raise ValueError('No se encontró referencia')
    return normalize(BOOKS[m[1].lower()],m[2])

def normalize(book,ref):
    return canonical_reference(book+' '+ref.replace(':',','))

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
FUNERAL_SOURCE='https://www.usccb.org/prayer-and-worship/sacraments-and-sacramentals/bereavement-and-funerals/gospels'
FUNERAL_REFERENCES={'Jn 14, 1-6','Jn 6, 37-40','Mt 25, 31-46','Jn 11, 17-27','Jn 11, 21-27'}

def official_reference(day,preferred=None):
    # CEE permits readings from the Masses for the Dead on 2 November. These
    # are explicit lectionary options, not a generic majority-vote exception.
    if (day.month,day.day)==(11,2):
        return (preferred if preferred in FUNERAL_REFERENCES else 'Jn 14, 1-6'),FUNERAL_SOURCE
    # The Cathedral's Spanish Vigil booklet explicitly provides all three
    # cycles. The morning of Holy Saturday has no Mass Gospel.
    if day == pascua(day.year)-dt.timedelta(days=1):
        ref={1:'Mt 28, 1-10',2:'Mc 16, 1-7',0:'Lc 24, 1-12'}[day.year % 3]
        return ref,'https://www.catedraldesevilla.es/wp-content/uploads/2024/03/Vigilia-Pascual-Espanol-1.pdf'
    # The short Passion is explicitly authorized by the CEE lectionary for B.
    # It must not be confused with the separate Gospel of the palm procession.
    if day == pascua(day.year)-dt.timedelta(days=7) and day.year % 3 == 2:
        return 'Mc 15, 1-39','https://www.conferenciaepiscopal.es/liturgia/bssdr.pdf'
    if (day.month,day.day)==(12,24) and day.weekday()!=6:
        return 'Lc 1, 67-79','https://www.conferenciaepiscopal.es/evangelio/24-de-diciembre-misa-de-la-manana/'
    if (day.month,day.day)==(1,7) and day.weekday()!=6:
        return 'Mt 4, 12-17.23-25','https://www.conferenciaepiscopal.es/evangelio/7-de-enero/'
    if day==dt.date(2027,1,26):
        return 'Mc 3, 31-35','https://www.conferenciaepiscopal.es/evangelio/martes-de-la-iii-semana-del-tiempo-ordinario/'
    return None

def common_passage(found):
    try:
        refs={canonical_reference(v['reference']) for v in found.values()}
    except (ValueError,TypeError,KeyError):
        return None
    if len(found)<2: return None
    if len(refs)==1: return next(iter(refs))
    stripped={re.sub(r'(?<=\d)[a-f]+(?=[\s.,;\-]|$)','',ref) for ref in refs}
    if len(stripped)!=1: return None
    # Compare suffixes by token position, not verse number.
    def limits(ref):
        return {i:m[2] for i,m in enumerate(re.finditer(r'(\d+)([a-f]*)',ref)) if m[2]}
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
        m=re.search(r'\bEvangelio\s+(Mt|Mc|Lc|Jn)\s+('+REF_PATTERN+r')(?=\s|▼|$)',body)
        if not m: raise ValueError('Sección Evangelio no encontrada')
        ref=normalize(m[1],m[2])
    elif name=='Vatican News':
        # Only the heading and immediately following reading, never the commentary.
        m=re.search(r'Evangelio del Día\s+(?:(?:Lectura del santo evangelio|Pasión de nuestro Señor Jesucristo) según san\s+)?(Mateo|Marcos|Lucas|Juan)\s*\(?\s*('+REF_PATTERN+r')(?=\s|\)|$)',body,re.I)
        if not m: raise ValueError('Encabezado de Evangelio no encontrado')
        ref=normalize(BOOKS[m[1].lower()],m[2])
    elif name=='Opus Dei':
        if not re.search(r'(?<!\d)0?'+str(day.day)+r'/0?'+str(day.month)+r'/'+str(day.year)+r'(?!\d)',body):
            raise ValueError('Fecha no confirmada')
        m=re.search(r'\bEvangelio\s*\(\s*(Mt|Mc|Lc|Jn)\s+('+REF_PATTERN+r')\s*\)',body)
        if not m: raise ValueError('Sección Evangelio no encontrada')
        ref=normalize(m[1],m[2])
    else:
        ref=citation(''.join(p.parts))
    record={'reference':ref,'url':url,'date':day.isoformat(),'image':p.meta.get('og:image') if name=='Sevilla' else None}
    if name=='Sevilla':
        quote=sevilla_quote(body,ref)
        if quote: record['quote']=quote
    return record

def annual_cee(day, found=None):
    path=Path(__file__).parent/'reserva'/'calendario-cee.json'
    if not path.exists():return None
    try:
        data=read_json(path)
    except (ValueError,OSError) as exc:
        warnings.warn('Calendario CEE no disponible: '+type(exc).__name__,RuntimeWarning)
        return None
    for year in reversed(list(data.values())):
        if (not isinstance(year,dict) or year.get('schema_version')!=2
                or year.get('comparison_method')!='two_independent_institutions_excluding_cee'
                or year.get('validated') is not True
                or type(year.get('checked')) is not int or year['checked']<25
                or type(year.get('agree')) is not int or year['agree']/year['checked']<.95
                or not isinstance(year.get('rows'),dict)):continue
        row=year.get('rows',{}).get(day.isoformat(),{})
        if row.get('validation_blocked'): continue
        candidates=row.get('preferred_candidates',row.get('candidates',[]))
        if row.get('date')!=day.isoformat() or not candidates:continue
        chosen=candidates[0]
        if len(candidates)>1:
            if not found: continue
            choices=[]
            for index,candidate in enumerate(candidates):
                matching={name:source for name,source in found.items()
                          if common_passage({'cee':{'reference':candidate},name:source})}
                if matching:
                    choices.append(('Sevilla' in matching,len(matching),-index,candidate))
            if not choices: continue
            chosen=max(choices)[3]
        return {'reference':chosen,'url':row['url'],'image':None,
                'date':day.isoformat(),'liturgical_context':row.get('selected_context','day'),
                'allowed_alternatives':candidates,
                'calendar_sha256':year['sha256'],'pages':row.get('preferred_pages',row.get('pages',[]))}
    return None

def resolve(day):
    from reserva_evangelios import source_family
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
    annual=annual_cee(day,found)
    if annual: found['CEE (calendario anual)']=annual
    decision=official_reference(day,found.get('Sevilla',{}).get('reference'))
    rule_name='CEE (regla fija)'
    if decision:
        ref,url=decision
        if urllib.parse.urlparse(url).hostname=='www.catedraldesevilla.es':
            rule_name='Catedral de Sevilla (Vigilia Pascual)'
        elif urllib.parse.urlparse(url).hostname=='www.usccb.org':
            rule_name='USCCB (lecturas de difuntos)'
        found[rule_name]={'reference':ref,'url':url,'image':None,'date':day.isoformat()}
    votes=Counter(v['reference'] for v in found.values())
    institutions={ref:{source_family(v) for v in found.values() if v['reference']==ref}-{None}
                  for ref in votes}
    if len(votes)!=1 or not votes or max(map(len,institutions.values()))<2:
        collect([(k,v) for k,v in candidates.items() if k in ('Vatican News','Opus Dei')])
        # A legitimate annual alternative may only become identifiable after
        # the first sources fail and the backup providers have replied.
        updated_annual=annual_cee(day,found)
        if updated_annual:
            annual=updated_annual
            found['CEE (calendario anual)']=annual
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
    count=len({source_family(s) for s in selected.values()}-{None})
    if count<2: raise ValueError('No hay dos fuentes independientes')
    row={'resolver_version':2,'date':day.isoformat(),'reference':ref,'sources':selected,'disagreements':{k:v for k,v in found.items() if k not in selected},'image':selected.get('Sevilla',{}).get('image'),'sevilla_quote':selected.get('Sevilla',{}).get('quote'),'verified_by':count}
    if annual:
        row['liturgical_context']=annual.get('liturgical_context','day')
    if day==pascua(day.year)-dt.timedelta(days=1):
        row['liturgical_context']='easter_vigil'
        row['liturgical_label']='Vigilia Pascual; el Sábado Santo no tiene misa durante el día'
    elif (day.month,day.day)==(11,2):
        row['liturgical_context']='all_souls_option'
        row['liturgical_label']='Fieles Difuntos; una de las lecturas admitidas en el leccionario'
        row['selection_policy']='La CEE permite elegir lecturas de las misas de difuntos; se prefiere la opción local si está documentada.'
    return row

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

