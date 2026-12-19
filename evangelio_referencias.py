"""Diagnóstico y reserva de referencias. Nunca publica en redes."""
import datetime as dt
import json
import re
import sys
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
        except Exception:
            if attempt: raise
            time.sleep(1)

BOOKS={'mateo':'Mt','marcos':'Mc','lucas':'Lc','juan':'Jn'}
def citation(text):
    m=re.search(r'evangelio\s+según\s+san\s+(Mateo|Marcos|Lucas|Juan)\s*\(?\s*(\d+\s*,\s*\d+[a-z]?(?:\s*[-–.,]\s*\d+[a-z]?)*)(?:\s*\))?',text,re.I)
    if not m:
        m=re.search(r'evangelio\s+según\s+(?:san\s+)?(Mateo|Marcos|Lucas|Juan)\s*[\n\r ]*(?:\(\s*)?(\d+\s*[,:\u002c]\s*\d+[a-z]?(?:\s*[-–.,]\s*\d+[a-z]?)*)(?:\s*\))?',text,re.I)
    if not m: raise ValueError('No se encontró referencia')
    return BOOKS[m[1].lower()]+' '+re.sub(r'\s+','',m[2]).replace('–','-').replace(',',', ',1)

def urls(day):
    return {
        'Sevilla': 'https://www.archisevillasiempreadelante.org/palabraviva-'+day.strftime('%d-%m-%y')+'/',
        'Dominicos':'https://www.dominicos.org/predicacion/evangelio-del-dia/'+day.strftime('%d-%m-%Y')+'/',
        'Lecturas del Día':'https://lecturasdeldia.org/'+day.strftime('%Y/%m/%d')+'/'
    }

def resolve(day):
    found={}
    for name,url in urls(day).items():
        try:
            p=fetch(url)
            if name=='Lecturas del Día':
                body=' '.join(''.join(p.parts).split())
                stamp=re.search(r'(?<!\d)'+str(day.day)+r'/0?'+str(day.month)+r'/'+str(day.year)+r'(?!\d)',body)
                if not stamp: raise ValueError('Fecha no confirmada')
                m=re.search(r'\bEvangelio\s+(Mt|Mc|Lc|Jn)\s+(\d+\s*,\s*\d+[a-z]?(?:\s*[-–.,]\s*\d+[a-z]?)*)(?=\s|▼|$)',body)
                if not m: raise ValueError('Sección Evangelio no encontrada')
                ref=m[1]+' '+re.sub(r'\s+','',m[2]).replace('–','-').replace(',',', ',1)
            else:
                ref=citation(p.meta.get('og:description','')+'\n'+''.join(p.parts))
            found[name]={'reference':ref,'url':url,'image':p.meta.get('og:image') if name=='Sevilla' else None}
        except Exception as e:
            print(name,day,type(e).__name__,str(e),file=sys.stderr)
    votes=Counter(v['reference'] for v in found.values())
    if not votes: raise ValueError('No hay fuentes')
    ref,n=votes.most_common(1)[0]
    if n<2 or len(votes)>1:
        raise ValueError('Sin consenso: '+str(found))
    selected=next(v for v in found.values() if v['reference']==ref)
    return {'date':day.isoformat(),'reference':ref,'sources':found,'image':selected['image'],'verified_by':n}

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
