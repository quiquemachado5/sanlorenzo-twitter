from datetime import date, timedelta, datetime, time
from zoneinfo import ZoneInfo
from pathlib import Path
import json
ROOT=Path(__file__).parent
TZ=ZoneInfo('Europe/Madrid')
D=timedelta

def pascua(y):
 a=y%19;b,c=divmod(y,100);d,e=divmod(b,4);f=(b+8)//25;g=(b-f+1)//3;h=(19*a+b-d-g+15)%30;i,k=divmod(c,4);l=(32+2*e+2*i-h-k)%7;m=(a+11*h+22*l)//451;n=h+l-7*m+114
 return date(y,n//31,n%31+1)
def domingo_despues(d): return d+D(days=(6-d.weekday())%7 or 7)
def fechas(y):
 p=pascua(y); adv=domingo_despues(date(y,11,26)); baut=domingo_despues(date(y,1,6)); nav=date(y,12,25)
 f={}; rows=json.loads((ROOT/'celebraciones.json').read_text())
 for r in rows:
  rule=r['regla']; k=r['id']
  if isinstance(rule,list): day=date(y,*rule)
  elif isinstance(rule,int): day=p+D(days=rule)
  else: day={'bautismo':baut,'palabra':baut+D(days=14),'cristo_rey':adv-D(days=7),'adv1':adv,'adv2':adv+D(days=7),'adv3':adv+D(days=14),'adv4':adv+D(days=21),'familia':date(y,12,30) if nav.weekday()==6 else domingo_despues(nav),'domund':date(y,10,31)-D(days=(date(y,10,31).weekday()-6)%7+7),'diocesana':adv-D(days=21)}[rule]
  if k=='jose':
   if p-D(days=7)<=day<p: day=p-D(days=8)
   elif day.weekday()==6: day+=D(days=1)
  if k=='anunciacion':
   if p-D(days=7)<=day<=p+D(days=7): day=p+D(days=8)
   elif day.weekday()==6: day+=D(days=1)
  if k=='juan_bautista' and day==p+D(days=68): day-=D(days=1)
  if k=='inmaculada' and day.weekday()==6: day+=D(days=1) # default universal; override Spain by year
  override=json.loads((ROOT/'excepciones.json').read_text()).get(str(y),{}).get(k,'default')
  if override is None: continue
  if override!='default': day=date.fromisoformat(override)
  f[k]=(day,r)
 result=[]; counts={}
 for day,r in sorted(f.values(),key=lambda z:(z[0],z[1]['prioridad'],z[1]['id'])):
  idx=counts.get(day,0);counts[day]=idx+1
  hour=[9,12,18,20][idx] if idx<4 else 21
  # Year in header distinguishes annual posts; three independently worded formats.
  name=r['nombre']; reflection=r['reflexion']; text=[f'{name} | {y}\n\n{reflection}',f'{name} · {y}\n\n{reflection}\n\nUnidos en la oración.',f'{name} ({y})\n\n{reflection}\n\nParroquia de San Lorenzo Mártir.'][y%3]
  result.append({'id':r['id'],'fecha':day.isoformat(),'hora':datetime.combine(day,time(hour),TZ).isoformat(),'texto':text})
 return result
if __name__=='__main__':
 import sys
 print(json.dumps(fechas(int(sys.argv[1]) if len(sys.argv)>1 else datetime.now(TZ).year),ensure_ascii=False,indent=2))
