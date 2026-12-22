"""Configuration locale de SEN-PERF. Python standard uniquement."""
import os
from pathlib import Path
import shutil
import subprocess
import time
import webbrowser
import ollama_bridge as api

def start():
    base=Path(os.environ.get('LOCALAPPDATA',''))/'Programs'/'Ollama'
    path=shutil.which('ollama') or (str(base/'ollama.exe') if (base/'ollama.exe').exists() else None)
    try:
        return path,api.installed()
    except api.Unavailable:
        if not path:
            print("Installez Ollama depuis https://ollama.com/download/windows puis relancez ce programme.")
            if os.name=='nt':webbrowser.open('https://ollama.com/download/windows')
            raise SystemExit(1)
    print('Démarrage du serveur Ollama local…')
    env=dict(os.environ,OLLAMA_HOST='127.0.0.1:11434',OLLAMA_NO_CLOUD='1')
    subprocess.Popen([path,'serve'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                     stdin=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    for _ in range(25):
        time.sleep(.5)
        try:
            return path,api.installed()
        except api.Unavailable:pass
    raise api.Unavailable('Ouvrez Ollama, vérifiez le port 11434 et réessayez.')

def main():
    print('\nSEN-PERF AI  ·  Ollama sur ce PC')
    print('Entrée   Activer ou changer le modèle local')
    print('0        Désactiver les appels au modèle et garder les calculs')
    choice=input('Votre choix > ').strip()
    if choice=='0':
        api.save('off')
        print('Ollama désactivé pour ce dossier. Actualisez SEN-PERF.')
        return
    if choice:return
    path,models=start()
    print('Modèles installés sur cet ordinateur')
    for model in models:print('  '+model)
    default=next((k for k in api.PREFERRED if k in models),api.DEFAULT)
    print('Choix léger recommandé : qwen2.5:1.5b (environ 1 Go). Autre option : qwen2.5:3b (environ 2 Go).')
    print('Pour réutiliser un modèle existant, recopiez son nom complet, par exemple llama3.2:1b.')
    model=input(f'Modèle local [{default}] > ').strip() or default
    if not api.valid(model):
        raise ValueError('Indiquez un modèle local avec sa version, par exemple qwen2.5:1.5b.')
    if model not in models:
        if not path:raise ValueError('Programme ollama introuvable. Ouvrez Ollama puis réessayez.')
        if input('Télécharger ce modèle avec une connexion Internet ? [O/n] > ').strip().lower() not in ('o','oui',''):
            return
        subprocess.run([path,'pull',model],check=True,
                       env=dict(os.environ,OLLAMA_HOST='127.0.0.1:11434',OLLAMA_NO_CLOUD='1'))
    print('Test de compréhension sur une question fictive. Le premier chargement peut prendre une minute.')
    api.verify(model)
    api.save(model)
    print('Test réussi avec '+model+'. Ouvrez ou actualisez SEN-PERF puis choisissez Assistant IA.')

if __name__=='__main__':
    try:
        main()
    except (api.Unavailable,OSError,ValueError,subprocess.SubprocessError) as exc:
        print('Configuration inchangée.',exc)
        raise SystemExit(1)

