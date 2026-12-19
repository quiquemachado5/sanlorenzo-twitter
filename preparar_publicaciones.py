"""Preparación autónoma de publicaciones. Sin redes sociales ni IA.

La edición histórica Torres Amat (1883-1884), transcripción Emendatio CC0,
se utiliza como respaldo textual y se identifica explícitamente.
La numeración litúrgica se verifica por separado; no se usan versículos parciales.
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo
from reserva_evangelios import load, verified, save
from calendario import fechas

ROOT=Path(__file__).parent
BIBLE=ROOT/'reserva'/'biblia'
POSTS=ROOT/'reserva'/'publicaciones.json'
API='https://emendatio.reverdin.eu/api/v1/bibles/es-torres-amat-1884/'
CREDIT='Biblia Torres Amat, ed. 1883-1884 (Emendatio, CC0)'
LOCAL_CREDIT='Sevilla Siempre Adelante · Palabra Viva'

def credit_line(translation):
    if translation==CREDIT: return 'Biblia Torres Amat'
    if translation==LOCAL_CREDIT: return LOCAL_CREDIT
    raise ValueError('Procedencia no reconocida')

def local_quote(row):
    source=row.get('sources',{}).get('Sevilla',{})
    quote=source.get('quote')
    if source.get('reference')!=row.get('reference') or not isinstance(quote,str): return None
    if not 20<=len(quote)<=110 or not 4<=len(quote.split())<=20 or any(x in quote for x in ('http','#','<','>','\n')): return None
    return quote
BOOKS={'Mt':'MAT','Mc':'MRK','Lc':'LUK','Jn':'JHN'}
COUNTS={'MAT':28,'MRK':16,'LUK':24,'JHN':21}

def read_json(url):
    req=urllib.request.Request(url,headers={'User-Agent':'SanLorenzoCalendar/1.0'})
    with urllib.request.urlopen(req,timeout=20) as r:
        if r.url!=url: raise ValueError('Redirección inesperada en Biblia')
        raw=r.read(2000001)
    if len(raw)>2000000: raise ValueError('Respuesta excesiva')
    return json.loads(raw)

def chapter(book,num,cache=BIBLE,offline=False):
    if book not in COUNTS or not 1<=num<=COUNTS[book]: raise ValueError('Capítulo inválido')
    p=cache/(book+'-'+str(num)+'.json')
    if p.exists(): data=json.loads(p.read_text(encoding='utf-8'))
    else:
        if offline: raise FileNotFoundError(p)
        data=read_json(API+book+'/'+str(num)+'.json')
    if data.get('work')!='es-torres-amat-1884' or data.get('book')!=book or str(data.get('chapter'))!=str(num) or data.get('licence')!='CC0-1.0':
        raise ValueError('Identidad o licencia de capítulo no confirmada')
    verses={int(v['n']):v['text'] for v in data['verses'] if str(v.get('n','')).isdigit() and isinstance(v.get('text'),str) and v['text'].strip()}
    if not verses: raise ValueError('Capítulo vacío')
    if not p.exists():
        cache.mkdir(parents=True,exist_ok=True)
        tmp=p.with_suffix('.tmp')
        tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
        tmp.replace(p)
    return verses

def verse_candidates(ref):
    """Use only wholly included verses of a single-chapter reference.
    Cross-chapter and letter-suffixed spans are rejected rather than guessed.
    """
    m=re.fullmatch(r'(Mt|Mc|Lc|Jn) (\d+),\s*([\d.,\-abcf ]+)',ref)
    if not m:
        # For a cross-chapter reading only use the first wholly included verse.
        start=re.match(r'(Mt|Mc|Lc|Jn) (\d+),\s*(\d+)([a-z]?)[-–]',ref)
        if start and not start[4]:
            return BOOKS[start[1]],int(start[2]),[int(start[3])]
        raise ValueError('Referencia compleja pendiente de resolución: '+ref)
    book,num,segments=BOOKS[m[1]],int(m[2]),m[3].replace(' ','')
    result=[]
    for segment in re.split(r'[.,]',segments):
        match=re.fullmatch(r'(\d+)([a-z]?)(?:-(\d+)([a-z]?))?',segment)
        if not match: raise ValueError('Segmento inválido')
        a=int(match[1]); b=int(match[3] or match[1])
        if b<a or b-a>100: raise ValueError('Intervalo inválido')
        lo=a+bool(match[2]); hi=b-bool(match[4] or (not match[3] and match[2]))
        result.extend(range(lo,hi+1))
    if not result: raise ValueError('No hay versículos completos')
    return book,num,sorted(set(result))

def quote_for(ref,cache=BIBLE,offline=False):
    book,num,allowed=verse_candidates(ref)
    verses=chapter(book,num,cache,offline)
    candidates=[]
    for n in allowed:
        text=' '.join(verses.get(n,'').split())
        if not text or any(c in text for c in '[]<>'): continue
        # Select a literal complete sentence or clause contained in the verse.
        # Never construct a new sentence or join disjoint words.
        for fragment in re.findall(r'[^.!?;:]+[.!?;:]+(?:[»”])?',text):
            fragment=fragment.strip().strip('«»“”')
            if not 4<=len(fragment.split())<=22 or not 18<=len(fragment)<=112: continue
            candidates.append((abs(len(fragment)-80),n,fragment))
    if not candidates:
        # Last resort: a verbatim contiguous excerpt, marked explicitly by ellipsis.
        for n in allowed:
            words=' '.join(verses.get(n,'').split()).split()
            if len(words)<5: continue
            fragment=' '.join(words[:12]).rstrip(',;:').strip('«»“”')
            if 18<=len(fragment)<=110 and not any(c in fragment for c in '[]<>'):
                candidates.append((abs(len(fragment)-80),n,fragment+'…'))
    if not candidates: raise ValueError('No hay fragmento textual verificable')
    _,n,text=min(candidates)
    return {'quote':text,'verse':f'{ref.split()[0]} {num}, {n}','translation':CREDIT}

def stable_id(day): return 'evangelio-'+day.isoformat()
def format_post(day,ref,quote,translation=CREDIT):
    text=f"📖 EVANGELIO DEL DÍA | {day:%d/%m/%Y}\n\n«{quote}»\n\n{ref}\n\n{credit_line(translation)}\n#EvangelioDelDía #PalabraViva"
    # Conservative limit: all non-Latin characters count twice.
    if sum(1 if ord(c)<=0x10ff else 2 for c in text)>280:
        raise ValueError('Longitud excedida')
    return text

def gospel_post(day,row,cache=BIBLE,offline=False):
    if not verified(row,day): raise ValueError('Referencia no contrastada')
    local=local_quote(row)
    q={'quote':local,'verse':None,'translation':LOCAL_CREDIT} if local else quote_for(row['reference'],cache,offline)
    text=format_post(day,row['reference'],q['quote'],q['translation'])
    return {'id':stable_id(day),'fecha':day.isoformat(),
            'hora':dt.datetime.combine(day,dt.time(8),ZoneInfo('Europe/Madrid')).isoformat(),
            'texto':text,'reference':row['reference'],'quote':q['quote'],'verse':q['verse'],
            'translation':q['translation'],'sources':row['sources'],
            'image_candidate':row.get('image'),'image_fallback':'original-card',
            'sha256':hashlib.sha256(text.encode()).hexdigest()}

def build(start,horizon,offline=False,store=POSTS,cache=BIBLE):
    refs=load()
    existing=load(store)
    missing=[]
    for offset in range(horizon):
        day=start+dt.timedelta(days=offset)
        key=day.isoformat()
        try:
            row=refs.get(key,{})
            if not verified(row,day): raise ValueError('Sin referencia confirmada')
            old=existing.get(key,{})
            wanted=local_quote(row)
            target=LOCAL_CREDIT if wanted else CREDIT
            if old.get('reference')==row['reference'] and old.get('translation')==target:
                # A cached complete post survives network outages; re-check exact text and provenance.
                if (not wanted or old.get('quote')==wanted) and old.get('texto')==format_post(day,row['reference'],old.get('quote',''),target) and old.get('quote') and old.get('sha256')==hashlib.sha256(old['texto'].encode()).hexdigest():
                    old['sources']=row['sources']
                    if row.get('image'): old['image_candidate']=row['image']
                    continue
            existing[key]=gospel_post(day,row,cache,offline)
        except Exception as e:
            missing.append(key)
            print('PENDIENTE POST',key,str(e),flush=True)
    # Do not keep a stale, conflicting prepared post in the active window.
    for key in missing: existing.pop(key,None)
    existing={k:v for k,v in existing.items() if dt.date.fromisoformat(k)>=start-dt.timedelta(days=30)}
    save(existing,store)
    print('Publicaciones completas:',horizon-len(missing),'/',horizon)
    return existing,missing

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--start',type=dt.date.fromisoformat,default=dt.datetime.now(ZoneInfo('Europe/Madrid')).date())
    parser.add_argument('--horizon',type=int,default=14)
    parser.add_argument('--offline',action='store_true')
    args=parser.parse_args()
    if not 1<=args.horizon<=366: parser.error('Horizonte inválido')
    _,missing=build(args.start,args.horizon,args.offline)
    if missing: raise SystemExit('Fechas sin publicación completa: '+', '.join(missing))

if __name__=='__main__': main()
