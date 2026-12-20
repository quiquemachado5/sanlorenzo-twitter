"""Reserva persistente de referencias y breves citas de Sevilla. Nunca publica."""
import argparse
import datetime as dt
import re
import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlparse
from evangelio_referencias import resolve
from almacenamiento import read_json, write_json
from referencias_biblicas import parse_reference

ROOT=Path(__file__).parent
STORE=ROOT/'reserva'/'evangelios.json'

def load(path=STORE):
    return read_json(path)

def save(rows,path=STORE):
    write_json(rows, path)

SOURCE_HOSTS = {
    'archisevillasiempreadelante.org': 'Sevilla',
    'dominicos.org': 'Dominicos',
    'lecturasdeldia.org': 'Lecturas del Día',
    'vaticannews.va': 'Vatican News',
    'opusdei.org': 'Opus Dei',
    'conferenciaepiscopal.es': 'CEE',
    'catedraldesevilla.es': 'Sevilla',
    'usccb.org': 'USCCB',
}

def source_family(source):
    """Count publishers, never two labels for the same institution."""
    if not isinstance(source, dict) or not isinstance(source.get('url'), str):
        return None
    try:
        parsed = urlparse(source['url'])
        if (parsed.scheme != 'https' or parsed.username or parsed.password
                or parsed.port not in (None, 443) or parsed.fragment):
            return None
        host = (parsed.hostname or '').removeprefix('www.')
        return SOURCE_HOSTS.get(host)
    except ValueError:
        return None

def verified(row,day):
    if not isinstance(row, dict) or row.get('date') != day.isoformat(): return False
    count = row.get('verified_by')
    if type(count) is not int or count < 2: return False
    ref=row.get('reference')
    sources=row.get('sources',{})
    if (not isinstance(ref, str) or len(ref) > 120
            or not isinstance(sources, dict) or len(sources) < count):
        return False
    try:
        parse_reference(ref)
    except ValueError:
        return False
    families = set()
    for source in sources.values():
        family = source_family(source)
        if not family or source.get('reference') != ref:
            return False
        if 'date' in source and source['date'] != day.isoformat():
            return False
        # If a provider URL encodes a civil date, it must belong to this day.
        # Annual PDFs and fixed lectionary pages intentionally have no date.
        source_path=urlparse(source['url']).path
        patterns=[(r'/(?:evangelio-del-dia|homilia)/(\d{1,2})-(\d{1,2})-(\d{4})/?$',False),
                  (r'/palabraviva-(\d{2})-(\d{2})-(\d{2})/?$',False),
                  (r'/(\d{4})/(\d{2})/(\d{2})(?:/|\.html)?$',True),
                  (r'/gospel/(\d{4})-(\d{2})-(\d{2})/?$',True)]
        for pattern,year_first in patterns:
            match=re.search(pattern,source_path)
            if not match: continue
            numbers=list(map(int,match.groups()))
            year,month,date=numbers if year_first else numbers[::-1]
            if year<100:year+=2000
            try: url_day=dt.date(year,month,date)
            except ValueError:return False
            if url_day!=day:return False
        families.add(family)
    return len(families) >= count

def _date_key(key):
    if not isinstance(key, str): return None
    try:
        day = dt.date.fromisoformat(key)
        return day if day.isoformat() == key else None
    except ValueError:
        return None

def preview(row,day):
    if not verified(row,day): raise ValueError('Reserva no validada para esa fecha')
    url=row['sources'].get('Sevilla',row['sources'].get('Lecturas del Día',next(iter(row['sources'].values()))))['url']
    text=f"📖 EVANGELIO DEL DÍA | {day:%d/%m/%Y}\n\n{row['reference']}\n\nLectura completa: {url}\n\n#EvangelioDelDía #PalabraViva"
    if len(text)>280: raise ValueError('Longitud excedida')
    return text

def refresh(start,horizon,batch,path=STORE):
    if not 1 <= horizon <= 366 or not 1 <= batch <= 366:
        raise ValueError('Rango de reserva inválido')
    path = Path(path)
    rows=load(path)
    invalid_keys = [key for key in rows if _date_key(key) is None]
    if invalid_keys:
        warnings.warn(f'{len(invalid_keys)} claves de reserva no son fechas ISO; se omiten',
                      RuntimeWarning, stacklevel=2)
        rows = {key: value for key, value in rows.items() if _date_key(key) is not None}
    end=start+dt.timedelta(days=horizon)
    missing=[start+dt.timedelta(days=i) for i in range(horizon) if not verified(rows.get((start+dt.timedelta(days=i)).isoformat(),{}),start+dt.timedelta(days=i))]
    # Revisit today's and tomorrow's metadata even when already cached,
    # because the principal source publishes its photos only near the date.
    near=[start+dt.timedelta(days=i) for i in range(min(2,horizon))]
    attempts_path=path.with_name('intentos.json')
    attempts={key:value for key,value in load(attempts_path).items()
              if _date_key(key) is not None and type(value) is int and value >= 0}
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
        except Exception as e: return day,None,str(e)[:500]
    # A bounded pool advances the reserve without excessive simultaneous requests.
    with ThreadPoolExecutor(max_workers=2) as pool:
        for day,row,error in pool.map(check,work):
            if error:
                print('PENDIENTE',day,error,flush=True)
                key=day.isoformat()
                attempts[key]=min(attempts.get(key,0)+1,1_000_000)
                continue
            old=rows.get(day.isoformat(),{})
            if verified(old, day) and old.get('reference')==row['reference']:
                if old.get('image') and not row.get('image'): row['image']=old['image']
                cached=old.get('sources',{}).get('Sevilla',{})
                new=row['sources'].get('Sevilla',{})
                if cached.get('quote') and not new.get('quote') and cached.get('reference')==row['reference']:
                    row['sources']['Sevilla']=dict(cached,cached=True)
                    row['verified_by']=len({source_family(s) for s in row['sources'].values()}-{None})
                    row['sevilla_quote']=cached['quote']
            if not verified(row, day):
                # Cached metadata must never turn a valid new reading into an
                # invalid record. Keep the existing record and retry later.
                attempts[day.isoformat()] = min(attempts.get(day.isoformat(), 0)+1, 1_000_000)
                continue
            row['last_checked_at'] = dt.datetime.now(dt.timezone.utc).isoformat()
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
    print('Primeras fechas pendientes:',', '.join(map(str,missing[:30])))
    if len(missing) > 30: print('Otras fechas pendientes:',len(missing)-30)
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

