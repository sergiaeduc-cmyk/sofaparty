"""Sofà Party. Servidor opcional per a una Wi-Fi domèstica de confiança."""
import ipaddress
import os
import hmac
import json
from pathlib import Path
import re
import socket
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

GAME = Path(__file__).with_name('SofaParty.html').read_bytes()
NETWORKS = [ipaddress.ip_network(n) for n in ('192.168.0.0/16','10.0.0.0/8','172.16.0.0/12')]
rooms = {}
mutex = threading.Lock()

def private(ip):
    try:
        return any(ipaddress.ip_address(ip) in subnet for subnet in NETWORKS)
    except ValueError:
        return False

def move(q, local=False):
    now = time.monotonic()
    op, key, room, n = (q.get(k) for k in ('op','key','room','n'))
    if not (re.fullmatch('(?:[a-f0-9]{10}){1,2}',room) and re.fullmatch('[a-f0-9]{32}',key)):
        raise ValueError()
    for expired in [r for r,g in rooms.items() if now-g['time']>3600]:
        del rooms[expired]
    if op=='open' and local:
        if len(q.get('view',{}).get('people',[])) not in (2,3,4):
            raise ValueError()
        if room in rooms:
            if not hmac.compare_digest(rooms[room]['owner'],key):
                raise ValueError()
            return dict(taken=[bool(x and now-x[1]<18) for x in rooms[room]['seats']],batch=list(rooms[room]['queue']))
        if len(rooms)>=100:
            return {'error':'Servidor ple. Torna-ho a provar més tard.'}
        rooms[room] = dict(owner=key, view=q['view'], seats=[None]*5, queue=[], idx=0, time=now)
    game=rooms.get(room)
    if not game or now-game['time']>3600:
        return {'error':'Sala tancada. Torna a escanejar el codi QR.'}
    seats=game['seats']
    taken=[bool(s and now-s[1]<18) for s in seats]
    if op in ('host','open','close'):
        if not local or key!=game['owner']:
            raise ValueError()
        if op=='close':
            del rooms[room]
            return {'ok':1}
        if len(q.get('view',{}).get('people',[])) in (2,3,4):
            game['view']=q['view']
            count=len(q['view']['people'])
            for i in range(count,4):
                seats[i]=None
                taken[i]=False
            game['queue']=[x for x in game['queue'] if x['n']<count]
        game['time']=now
        game['queue']=[x for x in game['queue'] if x['id']>q.get('ack',0)]
        return dict(taken=taken,batch=list(game['queue']))
    view=game['view']
    if now-game['time']>90:
        return {'error':'La tele no respon.'}
    if op=='list':
        return dict(people=view['people'],taken=taken)
    if type(n)!=int or n not in range(5):
        raise ValueError()
    if op!='exit' and (any(taken[:4]) if n==4 else taken[4]):
        return {'error':'Ja hi ha un comandament en un altre mode. Torna a triar.'}
    if n!=4 and n>=len(view['people']):
        return {'error':'Plaça no disponible. Tria un altre personatge.'}
    shared=n==4
    can_share=shared and view['active'] in range(len(view['people'])) and view['phase'] in ('secret','act','hidden')
    player=(view['active'] if can_share else None) if shared else n
    if (taken[n] or op!='join') and (not seats[n] or seats[n][0]!=key):
        return {'error':'Plaça ocupada. Tria un altre personatge.'}
    if op=='exit':
        seats[n]=None
        return {'ok':1}
    seats[n]=(key,now)
    if op=='tap' and (can_share or (not shared and view['active'] in (n,-2))) and len(game['queue'])<120:
        t=q['tap']
        if t['stamp']==view['stamp'] and isinstance(t['action'],str) and len(t['action'])<=50:
            line=t.get('line',[])
            if not isinstance(line,list) or len(line)>1201 or not all(type(v)==int and 0<=v<=900 for v in line):
                raise ValueError()
            game['idx']+=1
            game['queue'].append(dict(n=player,id=game['idx'],action=t['action'],stamp=t['stamp'],line=line))
    filtered={k:v for k,v in view.items() if k not in ('cards','missionCards')}
    filtered['card']=view['cards'][player] if player is not None else ''
    filtered['mission']=view.get('missionCards',[])[player] if player is not None and player<len(view.get('missionCards',[])) else ''
    return filtered

class Party(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def allowed(self):
        return True
    def reply(self, body, mime='application/json', status=200):
        self.send_response(status)
        self.send_header('Content-Type', mime+'; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if urlsplit(self.path).path in ('/','/index.html','/SofaParty.html'):
            self.reply(GAME,'text/html')
        else:
            self.send_error(404)
    def do_POST(self):
        if (not self.allowed() or self.path!='/api/sala' or
          self.headers.get('Origin') not in self.server.origins or
          self.headers.get_content_type()!='application/json'):
            self.send_error(403)
            return
        try:
            size=int(self.headers.get('Content-Length',0))
            if not 0<size<=32000:
                raise ValueError()
            data=json.loads(self.rfile.read(size))
            with mutex:
                answer=move(data,True)
                body=json.dumps(answer).encode()
            self.reply(body,status=400 if 'error' in answer else 200)
        except (KeyError,ValueError,TypeError,AttributeError,RecursionError):
            self.reply(b'{"error":"Peticio incorrecta"}',status=400)

def main():
    port=int(os.environ.get('PORT','8080'))
    origins={x.strip().rstrip('/') for x in os.environ.get('PUBLIC_ORIGINS','http://localhost:8080,http://127.0.0.1:8080').split(',') if x.strip()}
    with ThreadingHTTPServer(('0.0.0.0',port),Party) as http:
        http.origins=origins
        http.serve_forever()

if __name__=='__main__':
    main()
