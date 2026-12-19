"""Reserva persistente de referencias y breves citas de Sevilla. Nunca publica."""
import argparse
import datetime as dt
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo
from evangelio_referencias import resolve

ROOT=Path(__file__).parent
STORE=ROOT/'reserva'/'evangelios.json'

def load(path=STORE):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}

def save(rows,path=STORE):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(rows,ensure_ascii=False,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    tmp.replace(path)

def verified(row,day):
    if row.get('date')!=day.isoformat() or row.get('verified_by',0)<2: return False
    ref=row.get('reference')
    sources=row.get('sources',{})
    return bool(ref) and isinstance(sources,dict) and len(sources)>=2 and all(x.get('reference')==ref for x in sources.values())

def preview(row,day):
    if not verified(row,day): raise ValueError('Reserva no validada para esa fecha')
    url=row['sources'].get('Sevilla',row['sources'].get('Lecturas del Día',next(iter(row['sources'].values()))))['url']
    text=f"📖 EVANGELIO DEL DÍA | {day:%d/%m/%Y}\n\n{row['reference']}\n\nLectura completa: {url}\n\n#EvangelioDelDía #PalabraViva"
    if len(text)>280: raise ValueError('Longitud excedida')
    return text

def refresh(start,horizon,batch,path=STORE):
    rows=load(path)
    end=start+dt.timedelta(days=horizon)
    missing=[start+dt.timedelta(days=i) for i in range(horizon) if not verified(rows.get((start+dt.timedelta(days=i)).isoformat(),{}),start+dt.timedelta(days=i))]
    # Revisit today's and tomorrow's metadata even when already cached,
    # because the principal source publishes its photos only near the date.
    near=[start+dt.timedelta(days=i) for i in range(min(2,horizon))]
    attempts_path=path.with_name('intentos.json')
    attempts=load(attempts_path)
    urgent=[d for d in missing if d<start+dt.timedelta(days=7)]
    later=sorted((d for d in missing if d not in urgent),key=lambda d:(attempts.get(d.isoformat(),0),d))
    # Persistent retry counts prevent a permanently missing future date from
    # starving the rest of the year.
    work=list(dict.fromkeys(near+urgent+later))[:batch]
    def check(day):
        try:
            row=resolve(day)
            if not verified(row,day): raise ValueError('Sin verificación')
            return day,row,None
        except Exception as e: return day,None,str(e)
    # A bounded pool advances the reserve without excessive simultaneous requests.
    with ThreadPoolExecutor(max_workers=2) as pool:
        for day,row,error in pool.map(check,work):
            if error:
                print('PENDIENTE',day,error,flush=True)
                key=day.isoformat()
                attempts[key]=attempts.get(key,0)+1
                continue
            old=rows.get(day.isoformat(),{})
            if old.get('reference')==row['reference']:
                if old.get('image') and not row.get('image'): row['image']=old['image']
                cached=old.get('sources',{}).get('Sevilla',{})
                new=row['sources'].get('Sevilla',{})
                if cached.get('quote') and not new.get('quote') and cached.get('reference')==row['reference']:
                    row['sources']['Sevilla']=dict(cached,cached=True)
                    row['verified_by']=len(row['sources'])
                    row['sevilla_quote']=cached['quote']
            attempts.pop(day.isoformat(),None)
            rows[day.isoformat()]=row
            save(rows,path)
    # Preserve valid cache during external outages; never overwrite with failure.
    rows={k:v for k,v in rows.items() if start-dt.timedelta(days=30)<=dt.date.fromisoformat(k)<end}
    save(rows,path)
    attempts={k:v for k,v in attempts.items() if start<=dt.date.fromisoformat(k)<end}
    save(attempts,attempts_path)
    missing=[start+dt.timedelta(days=i) for i in range(horizon) if not verified(rows.get((start+dt.timedelta(days=i)).isoformat(),{}),start+dt.timedelta(days=i))]
    print('Cobertura:',horizon-len(missing),'/',horizon)
    print('Fechas pendientes:',', '.join(map(str,missing)))
    return rows,missing

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--start',type=dt.date.fromisoformat,default=dt.datetime.now(ZoneInfo('Europe/Madrid')).date())
    parser.add_argument('--horizon',type=int,default=365)
    parser.add_argument('--batch',type=int,default=14)
    parser.add_argument('--preview',action='store_true')
    args=parser.parse_args()
    if not 1<=args.horizon<=366 or not 1<=args.batch<=366: parser.error('Rango inválido')
    if args.preview:
        print(preview(load().get(args.start.isoformat(),{}),args.start))
        return
    rows,missing=refresh(args.start,args.horizon,args.batch)
    if any(d<args.start+dt.timedelta(days=7) for d in missing): raise SystemExit('Cobertura insuficiente en los próximos siete días')

if __name__=='__main__': main()
