import os,json,urllib.request,sys
from datetime import datetime,timedelta,timezone
from calendario import fechas,TZ

def gql(query):
 req=urllib.request.Request('https://api.buffer.com',data=json.dumps({'query':query}).encode(),headers={'Authorization':'Bearer '+os.environ['BUFFER_API_KEY'],'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=30) as response: data=json.load(response)
 if data.get('errors'): raise RuntimeError(str(data['errors']))
 return data['data']
def q(s): return json.dumps(s,ensure_ascii=True)
def channels():
 for org in gql('query { account { organizations { id } } }')['account']['organizations']:
  for ch in gql('query { channels(input:{organizationId:'+q(org['id'])+'}) { id name service } }')['channels']:
   yield org['id'],ch

def main():
 now=datetime.now(TZ); end=now+timedelta(days=10)
 candidates=[r for y in range(now.year,end.year+1) for r in fechas(y) if now<datetime.fromisoformat(r['hora'])<=end]
 if '--channels' in sys.argv:
  for org,ch in channels(): print(org,ch)
  return
 if os.getenv('PUBLISH_ENABLED')!='true' or '--dry-run' in sys.argv:
  print(json.dumps(candidates,ensure_ascii=False,indent=2)); return
 target=os.environ['BUFFER_CHANNEL_ID']; matches=[(org,ch) for org,ch in channels() if ch['id']==target and ch['service'].lower() in ('twitter','x')]
 if len(matches)!=1: raise RuntimeError('No se ha encontrado el canal X configurado')
 org,ch=matches[0]; print('Canal:',ch['name'])
 if ch['name'].lower().lstrip('@')!='pqsanlorenzo': raise RuntimeError('Nombre de canal distinto de pqsanlorenzo; comprobar antes de activar')
 posts=[]; cursor=None
 while True:
  query='query { posts(first:50'+(',after:'+q(cursor) if cursor else '')+',input:{organizationId:'+q(org)+',filter:{status:[scheduled],channelIds:['+q(target)+']}}) { edges { node { id text dueAt } } pageInfo { hasNextPage endCursor } } }'
  page=gql(query)['posts']; posts.extend(e['node'] for e in page['edges'])
  if not page['pageInfo']['hasNextPage']: break
  cursor=page['pageInfo']['endCursor']
 slots=max(0,10-len(posts))
 for r in candidates:
  due=datetime.fromisoformat(r['hora']).astimezone(timezone.utc)
  # Match exact scheduled time or same text on the same local date; fail closed on occupied slot.
  matching=[p for p in posts if p.get('dueAt') and datetime.fromisoformat(p['dueAt'].replace('Z','+00:00'))==due]
  if matching:
   if any(p['text']==r['texto'] for p in matching): continue
   raise RuntimeError('Horario ocupado por otra publicación: '+r['hora'])
  if not slots: break
  result=gql('mutation { createPost(input:{text:'+q(r['texto'])+',channelId:'+q(target)+',schedulingType:automatic,mode:customScheduled,dueAt:'+q(due.isoformat())+'}) { ... on PostActionSuccess { post { id text dueAt } } ... on MutationError { message } } }')['createPost']
  if not result.get('post'): raise RuntimeError(str(result))
  print('Programada',r['id'],result['post']['id']);posts.append(result['post']);slots-=1
if __name__=='__main__': main()
