"""Reserva persistente de citas verificadas. No publica ni guarda textos de terceros."""
import argparse
import datetime as dt
import json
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
    return bool(ref) and sum(x.get('reference')==ref for x in row.get('sources',{}).values())>=2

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
    for day in missing[:batch]:
        try:
            row=resolve(day)
            if not verified(row,day): raise ValueError('Sin verificación')
            rows[day.isoformat()]=row
            save(rows,path)
        except Exception as e:
            print('PENDIENTE',day,str(e),flush=True)
    # Preserve valid cache during external outages; never overwrite with failure.
    rows={k:v for k,v in rows.items() if start-dt.timedelta(days=30)<=dt.date.fromisoformat(k)<end}
    save(rows,path)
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
