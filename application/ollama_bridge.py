"""Client Ollama local, aussi utilisable avant l'installation de Django."""
import json
import os
import re
import tempfile
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from threading import BoundedSemaphore, Lock

CONFIG = Path(__file__).resolve().parent / '.ollama-model'
DEFAULT = 'qwen2.5:1.5b'
PREFERRED = ('qwen2.5:3b',DEFAULT,'llama3.2:3b','llama3.2:1b','qwen2.5:7b',
             'llama3.2:latest','qwen2.5:latest','qwen2.5:0.5b')
BUSY = BoundedSemaphore(1)
LOCK = Lock()
_cache = None
class Unavailable(Exception):
    pass

def valid(name):
    return (isinstance(name,str) and re.fullmatch(r'[a-zA-Z0-9][\w.-]{0,79}:[\w.-]{1,64}',name,re.ASCII)
            and not re.search('cloud|remote',name,re.I))

def preferred():
    try:
        name=CONFIG.read_text(encoding='utf8').strip()
    except FileNotFoundError:
        return ''
    except (OSError,UnicodeError):
        return 'off'
    return name if valid(name) else 'off'

def save(model):
    if model!='off' and not valid(model):
        raise ValueError('Nom de modèle non valide.')
    with tempfile.NamedTemporaryFile('w',dir=CONFIG.parent,delete=False,encoding='utf8') as fp:
        fp.write(model+'\n')
    os.replace(fp.name,CONFIG)

def call(endpoint,body=None,timeout=1):
    # Aucune redirection HTTP ni variable de proxy. Pas de client cloud.
    conn=HTTPConnection('127.0.0.1',11434,timeout=timeout)
    try:
        conn.request('GET' if body is None else 'POST','/api/'+endpoint,
                     body=None if body is None else json.dumps(body,ensure_ascii=False).encode(),
                     headers={'Content-Type':'application/json','Connection':'close'})
        reply=conn.getresponse()
        if reply.status!=200:
            raise Unavailable('Ollama a répondu HTTP '+str(reply.status))
        data=json.loads(reply.read(2_000_000))
        if not isinstance(data,dict) or data.get('error'):
            raise Unavailable('Réponse Ollama non exploitable')
        return data
    except (ValueError,HTTPException,OSError,OverflowError,RecursionError):
        raise Unavailable('Ollama indisponible ou délai dépassé') from None
    finally:
        conn.close()

def installed():
    tags=call('tags',timeout=0.65).get('models')
    if not isinstance(tags,list):raise Unavailable('Liste des modèles invalide')
    return [r['name'] for r in tags if isinstance(r,dict) and valid(r.get('name'))
            and not (r.get('remote_host') or r.get('remote_model'))]

def local(model):
    if not valid(model):raise Unavailable('Modèle local requis')
    info=call('show',{'model':model},timeout=1.8)
    if info.get('remote_host') or info.get('remote_model') or not info.get('model_info'):
        raise Unavailable('Modèle installé localement requis')
    if info.get('capabilities') and 'completion' not in info['capabilities']:
        raise Unavailable('Choisissez un modèle conversationnel')
    return model

def status(fresh=False):
    global _cache
    wanted=preferred()
    if wanted=='off':return {'model':'','label':'Calculs locaux · Ollama désactivé'}
    with LOCK:
        if not fresh and _cache and _cache[0]==wanted and time.monotonic()<_cache[1]:
            return dict(_cache[2])
        try:
            choices=installed()
            name=next((n for n in ((wanted,) if wanted else PREFERRED) if n in choices),'')
            if name:
                info={'model':local(name),'label':'Ollama local · '+name}
            else:
                info={'model':'','label':'Calculs locaux · modèle à installer'}
        except Unavailable:
            info={'model':'','label':'Calculs locaux · Ollama indisponible'}
        _cache=(wanted,time.monotonic()+(8 if info['model'] else 3),info)
        return dict(info)

def generate(model,system,question,properties,tokens=125,timeout=23):
    if not valid(model) or not BUSY.acquire(blocking=False):
        raise Unavailable('Modèle occupé ou invalide')
    try:
        schema={'type':'object','properties':properties,'required':list(properties),'additionalProperties':False}
        data=call('chat',dict(model=model,stream=False,format=schema,keep_alive='15m',
            options=dict(temperature=0,num_thread=min(2,os.cpu_count() or 1),num_ctx=3072,num_predict=tokens,seed=42),
            messages=[{'role':'system','content':system},{'role':'user','content':question}]),timeout)
        if data.get('done')!=True or data.get('done_reason')=='length':
            raise Unavailable('Réponse interrompue')
        content=json.loads(data['message']['content'])
        if not isinstance(content,dict) or set(content)!=set(properties):
            raise Unavailable('Format inattendu')
        for k,v in content.items():
            if not isinstance(v,str) or len(v)>600 or not v.strip() or ('enum' in properties[k] and v not in properties[k]['enum']):
                raise Unavailable('Valeur inattendue')
        return content
    except (KeyError,ValueError,TypeError,RecursionError):
        raise Unavailable('Réponse non validée') from None
    finally:
        BUSY.release()

def verify(model):
    local(model)
    res=generate(model,'Classe la demande dans le champ sujet.','Quel est mon chiffre d’affaires ?',
            {'sujet':{'type':'string','enum':['ventes','stocks']}},tokens=48,timeout=85)
    if res['sujet']!='ventes':raise Unavailable('Test de compréhension non concluant')

