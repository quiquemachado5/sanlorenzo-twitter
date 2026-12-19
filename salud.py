"""Informe de cobertura real, sin credenciales ni publicaciones."""
import datetime as dt
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo
from reserva_evangelios import load,verified,save
from preparar_publicaciones import POSTS,BIBLE,format_post

def audit(start,horizon=365):
    refs=load();posts=load(POSTS)
    good_refs=[];good_posts=[];missing=[];sources=Counter();translations=Counter()
    for i in range(horizon):
        day=start+dt.timedelta(days=i);key=day.isoformat()
        r=refs.get(key,{});p=posts.get(key,{})
        if verified(r,day):
            good_refs.append(key);sources.update(r['sources'].keys())
        try:
            if key not in good_refs or p.get('fecha')!=key or p.get('reference')!=r.get('reference'):
                raise ValueError('Referencia')
            text=format_post(day,p['reference'],p['quote'],p['translation'])
            if text!=p['texto'] or hashlib.sha256(text.encode()).hexdigest()!=p.get('sha256'):
                raise ValueError('Integridad')
            good_posts.append(key);translations[p['translation']]+=1
        except (ValueError,TypeError,KeyError):
            missing.append(key)
    consecutive=0
    for i in range(horizon):
        if (start+dt.timedelta(days=i)).isoformat() not in good_posts:break
        consecutive+=1
    return {'date':start.isoformat(),'horizon':horizon,'references_verified':len(good_refs),
            'posts_ready':len(good_posts),'consecutive_days_ready':consecutive,
            'missing':missing,'sources':dict(sources),'translations':dict(translations),
            'offline_chapters':len(list(BIBLE.glob('*.json'))),
            'health':'critical' if consecutive<7 else 'building' if consecutive<horizon else 'ready'}

def main():
    report=audit(dt.datetime.now(ZoneInfo('Europe/Madrid')).date())
    save(report,Path('reserva/estado.json'))
    msg=f"## Cobertura real del Evangelio\n\n- Referencias verificadas: **{report['references_verified']}/365**\n- Publicaciones completas: **{report['posts_ready']}/365**\n- Días consecutivos preparados: **{report['consecutive_days_ready']}**\n- Capítulos bíblicos locales: **{report['offline_chapters']}**\n- Estado: **{report['health']}**\n\n"
    if report['missing']:msg+='Primeras fechas pendientes: '+', '.join(report['missing'][:14])+'\n'
    print(msg)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as f:f.write(msg)
    if report['health']=='critical':raise SystemExit('Cobertura crítica inferior a 7 días')

if __name__=='__main__':main()
