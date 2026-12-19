"""Generar un paquete local de publicaciones e imágenes; jamás publica."""
import argparse
import datetime as dt
import hashlib
import io
import json
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo
from PIL import Image,ImageDraw,ImageFont,ImageOps
from calendario import fechas
from reserva_evangelios import load,verified
from preparar_publicaciones import POSTS,format_post,CREDIT,credit_line

ALLOWED='www.archisevillasiempreadelante.org'
MAX_BYTES=8_000_000
Image.MAX_IMAGE_PIXELS=20_000_000
FONTS=Path('/usr/share/fonts/truetype/dejavu')

def font(name,size): return ImageFont.truetype(str(FONTS/name),size)

def lines(draw,text,f,width):
    result=[]; line=''
    for word in text.split():
        trial=(line+' '+word).strip()
        if line and draw.textlength(trial,font=f)>width:
            result.append(line);line=word
        else: line=trial
    if line: result.append(line)
    return result

def original_card(day,reference,quote,path,translation=CREDIT):
    im=Image.new('RGB',(1200,675),'#f8f2e7')
    d=ImageDraw.Draw(im)
    d.rectangle((0,0,1200,16),fill='#a17c49')
    d.rounded_rectangle((38,38,1162,637),radius=18,outline='#c6a674',width=2)
    d.line((600,63,600,128),fill='#9d753c',width=6)
    d.line((577,85,623,85),fill='#9d753c',width=6)
    d.text((600,160),'EVANGELIO DEL DÍA',font=font('DejaVuSans-Bold.ttf',30),fill='#5b4b36',anchor='mm')
    d.text((600,203),day.strftime('%d/%m/%Y'),font=font('DejaVuSans.ttf',23),fill='#76654f',anchor='mm')
    size=48
    while size>=28:
        f=font('DejaVuSerif.ttf',size)
        wrapped=lines(d,'«'+quote+'»',f,1010)
        if len(wrapped)<=4: break
        size-=2
    if len(wrapped)>4: raise ValueError('Texto demasiado largo para la tarjeta')
    start=355-(len(wrapped)-1)*(size+12)/2
    for i,line in enumerate(wrapped): d.text((600,start+i*(size+12)),line,font=f,fill='#342a21',anchor='mm')
    d.text((600,520),reference,font=font('DejaVuSans-Bold.ttf',29),fill='#7b5836',anchor='mm')
    d.text((600,561),credit_line(translation),font=font('DejaVuSans.ttf',18),fill='#76654f',anchor='mm')
    d.text((600,603),'PARROQUIA DE SAN LORENZO MÁRTIR · SEVILLA',font=font('DejaVuSans.ttf',18),fill='#5b4b36',anchor='mm')
    im.save(path,'PNG')

def valid_url(url):
    p=urllib.parse.urlparse(url or '')
    return p.scheme=='https' and p.hostname==ALLOWED and not p.username and not p.password and p.path.startswith('/wp-content/uploads/')

def source_image(url,path):
    if not valid_url(url): raise ValueError('URL de imagen no autorizada')
    req=urllib.request.Request(url,headers={'User-Agent':'SanLorenzoCalendar/1.0'})
    with urllib.request.urlopen(req,timeout=15) as response:
        if not valid_url(response.url) or not response.headers.get_content_type().startswith('image/'):
            raise ValueError('Destino de imagen inválido')
        raw=response.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES: raise ValueError('Imagen demasiado grande')
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ('JPEG','PNG','WEBP'): raise ValueError('Formato inválido')
        if min(im.size)<200: raise ValueError('Resolución insuficiente')
        im=ImageOps.exif_transpose(im).convert('RGB')
        im.thumbnail((1600,1600))
        im.save(path,'JPEG',quality=90,optimize=True)

def build(start,horizon,out,offline=False):
    out.mkdir(parents=True,exist_ok=True)
    refs=load();posts=load(POSTS)
    end=start+dt.timedelta(days=horizon-1)
    result=[]; missing=[]
    for i in range(horizon):
        day=start+dt.timedelta(days=i);key=day.isoformat()
        r=refs.get(key,{});p=posts.get(key,{})
        if not verified(r,day) or p.get('reference')!=r.get('reference') or p.get('fecha')!=key or not p.get('quote'):
            missing.append(key);continue
        if p.get('texto')!=format_post(day,r['reference'],p['quote'],p.get('translation')) or p.get('sha256')!=hashlib.sha256(p['texto'].encode()).hexdigest():
            missing.append(key);continue
        # Always prepare a local image, even if the primary photo is available.
        fallback=out/(key+'-propia.png')
        original_card(day,p['reference'],p['quote'],fallback,p['translation'])
        image=fallback;origin='Tarjeta propia'
        if not offline and p.get('image_candidate'):
            try:
                image=out/(key+'-sevilla.jpg')
                source_image(p['image_candidate'],image)
                origin='Sevilla Siempre Adelante'
            except Exception as e:
                print('IMAGEN RESPALDO',key,str(e))
                image=fallback
        image_credit='Sevilla Siempre Adelante' if origin=='Sevilla Siempre Adelante' else 'Parroquia de San Lorenzo Mártir'
        final_text=p['texto']+'\nImagen: '+image_credit
        if sum(1 if ord(c)<=0x10ff else 2 for c in final_text)>280:
            raise ValueError('Publicación con crédito supera longitud permitida')
        result.append(dict(p,texto_base=p['texto'],texto=final_text,
                           sha256=hashlib.sha256(final_text.encode()).hexdigest(),
                           image_file=image.name,image_origin=origin,image_credit=image_credit,
                           fallback_file=fallback.name,image_sha256=hashlib.sha256(image.read_bytes()).hexdigest()))
    for year in range(start.year,end.year+1):
        for row in fechas(year):
            if start<=dt.date.fromisoformat(row['fecha'])<=end:
                # The daily Gospel owns 08:00; existing festival slots begin at 09:00.
                result.append(dict(row,image_file=None,image_origin=None))
    result.sort(key=lambda r:r['hora'])
    if len({r['hora'] for r in result})!=len(result): raise ValueError('Horarios duplicados')
    if len({(r['fecha'],r['id']) for r in result})!=len(result): raise ValueError('Identificadores duplicados')
    (out/'plan.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'estado.json').write_text(json.dumps({'start':str(start),'days':horizon,'gospels_ready':horizon-len(missing),'missing':missing,'posts_total':len(result)},indent=2),encoding='utf-8')
    print('Evangelios completos:',horizon-len(missing),'/',horizon,'; total publicaciones:',len(result))
    return missing

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--start',type=dt.date.fromisoformat,default=dt.datetime.now(ZoneInfo('Europe/Madrid')).date())
    parser.add_argument('--horizon',type=int,default=7)
    parser.add_argument('--out',type=Path,default=Path('simulacion'))
    parser.add_argument('--offline',action='store_true')
    a=parser.parse_args()
    if not 1<=a.horizon<=31: parser.error('Horizonte inválido')
    if build(a.start,a.horizon,a.out,a.offline): raise SystemExit('Hay días sin publicación completa')

if __name__=='__main__': main()
