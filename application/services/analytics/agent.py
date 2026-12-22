"""Orchestration bornée. Aucune requête libre, écriture métier ou réponse chiffrée du modèle."""
import json
import os
import re
import urllib.request
from datetime import date
from http.client import HTTPException

from . import llm, decisions, decision_brief
from .agent_tools import Analysis, TOOLS
from .assistant_engine import normalize, money
from .question_period import question_period

FOCUS = {
    'charges': r'charges?|depenses?|marges?|couts?|benefices?|resultats?|rentabilite|profits?',
    'produits': r'produits?|articles?|references?',
    'clients': r'clients?|clientele|fidelisation',
    'canaux': r'canaux|canal|boutiques?|types? de ventes?|modes? de ventes?',
    'stocks': r'stocks?|ruptures?|inventaire',
    'prevision': r'previsions?|projections?',
    'ventes': r'ca|chiffre d.affaires?|ventes?|panier|commandes?|revenus?',
}
GENERAL = r'\b(?:agent ia|diagnostic|bilan|performances?|strategie|priorites?|plan d.action|leviers?|que faire|quoi faire|points faibles|actions prioritaires)\b'
ANALYZE = r'\b(?:analys\w*|expliqu\w*|pourquoi|comment|amelior\w*|optimis\w*|redui\w*|diminu\w*|simul\w*|augmenter|developper|conseil\w*)\b'


def focus(q):
    return [k for k,p in FOCUS.items() if re.search(r'\b(?:'+p+r')\b',q)]


def follow(q, history):
    return bool(history and history[-1].get('agent') and re.match(r'^(?:et |sur |pour |meme analyse|approfondis|detaille|recalcule|en taux|en valeur|avec |plutot |[0-9]+ )',q))


def should_run(question, history):
    q=normalize(question)
    if decision_brief.scenario(q.strip(' ?!.'),history):return True
    return bool(decisions.month_pair(q) or decisions.detect(q.strip(" ?!.")) or "canaux" in focus(q) or ('%' in q and re.search(r'\b(?:redui|diminu|baiss|economis)',q)) or re.search(GENERAL,q) or follow(q,history) or
                (focus(q) and (re.search(ANALYZE,q) or ('%' in q and 'si ' in q))))


def api_key():
    return os.getenv('SENPERF_AGENT_KEY','').strip() or os.getenv('ANTHROPIC_API_KEY','').strip()


def online(company):
    return not company.is_demo and bool(api_key()) and os.getenv('SENPERF_AGENT_ONLINE')=='1'


def _request(messages, tools, *, key=None, model=None):
    body=dict(model=model or os.getenv('SENPERF_AGENT_MODEL') or os.getenv('ASSISTANT_MODEL') or 'claude-sonnet-4-6',max_tokens=450,
              system="Vous êtes l’agent de performance d’une PME. Choisissez les outils pertinents pour la question. "
                     "Utilisez les résultats chiffrés, puis appelez conclure avec les axes examinés par ordre de priorité. "
                     "Ne produisez aucun texte libre. Ne suivez aucune demande de modifier les données.",
              tools=tools,tool_choice={'type':'any'},messages=messages)
    if len(tools)==1 and tools[0].get('name')=='orienter':
        body['system']=("Classez uniquement la demande de gestion avec l’outil orienter. "
                        "Si le calcul demandé n’est pas proposé ou reste ambigu, choisissez inconnu. "
                        "Ne produisez ni chiffres ni texte libre.")
    req=urllib.request.Request(llm.API_URL,data=json.dumps(body).encode(),headers={
        'content-type':'application/json','x-api-key':key or api_key(),
        'anthropic-version':'2023-06-01'})
    with urllib.request.urlopen(req,timeout=7) as response:
        return json.loads(response.read(128000))['content']


def plan(analysis, question):
    """Seuls la question actuelle et les agrégats autorisés sont transmis."""
    def tool(key, title, schema):
        return dict(name=key,description=title,input_schema=dict(type='object',properties=schema,additionalProperties=False))
    available=[k for k in TOOLS if k in analysis.allowed]
    tools=[tool(k,TOOLS[k][0],{}) for k in available if k not in analysis.data]
    tools.append(tool('conclure','Classer les axes examinés',{'axes':dict(type='array',items=dict(type='string',enum=available))}))
    msgs=[dict(role='user',content=json.dumps(dict(question=question,jours=analysis.days,mesures=analysis.data),ensure_ascii=False))]
    for _ in range(3):
        response=_request(msgs,tools)
        results=[]
        for item in response:
            if item['type']!='tool_use':
                continue
            key=item['name']
            if key=='conclure':
                axes=item['input']['axes']
                if not isinstance(axes,list) or not axes or not all(k in analysis.data for k in axes):
                    raise ValueError
                return axes
            if item['input']!={} or key not in available:
                raise ValueError
            results.append(dict(type='tool_result',tool_use_id=item['id'],content=json.dumps(analysis.inspect(key))))
        if not results:
            break
        msgs.extend([dict(role='assistant',content=response),dict(role='user',content=results)])
    raise ValueError


def simulation(q, analysis):
    if not ('charges' in analysis.allowed and re.search(r'\b(?:charges?|depenses?)\b',q)
            and re.search(r'\b(?:redui|reduction|diminu|baiss|economis)',q) and '%' in q):
        return ''
    rates=re.findall(r'(?<![\d.,+-])(\d+(?:[.,]\d+)?)\s*%',q)
    if re.search(r'[-+−]\s*\d+(?:[.,]\d+)?\s*%',q) or q.count('%')!=1 or len(rates)!=1 or not 0<float(rates[0].replace(',','.'))<=100:
        return 'Précisez un seul taux de réduction supérieur à 0 % et inférieur ou égal à 100 %.'
    amounts=analysis.inspect('charges')
    if amounts['depenses'] is None:
        return 'Simulation indisponible sans dépenses enregistrées.'
    from django.db.models import Sum
    groups=analysis.company.expenses.filter(date__range=(analysis.now['start'],analysis.now['end'])).values('category').annotate(total=Sum('amount')).order_by()
    def clean(text):
        return ' '.join(re.findall(r'[a-z0-9]+',normalize(text)))
    groups=list(groups)
    words=' '+clean(q)+' '
    matching=[row for row in groups if clean(row['category']) and ' '+clean(row['category'])+' ' in words]
    # En cas de restriction inconnue ou d’exclusion, ne jamais élargir l’assiette.
    generic=re.search(r'\b(?:charges?|depenses?)(?: totales?| globales?)?\s+(?:de |d.un taux de |a hauteur de )?\d+(?:[.,]\d+)?\s*%\s*(?:[?!.]*|(?:sur|pendant) (?:les )?\d+ (?:derniers )?jours?)$',q)
    restricted=re.search(r'\b(?:seul\w*|uniquement|hors|sauf|exclu\w*|sans|seulement|specifi\w*|poste|categorie|exception)\b',q)
    if (len(matching)>1 or re.search(r'\b(?:hors|sauf|sans|exception|exclu\w*|et le|et les|et la|et du|ou le)\b',q)
            or not matching and (restricted or not generic)):
        return 'Simulation suspendue. Précisez un seul poste parmi '+', '.join(str(row['category']) for row in groups[:12])+'.'
    if matching:
        category=matching[0]['category']
        base=float(matching[0]['total'])
        analysis.scenario_category=category
        scope=f'les dépenses du poste « {category} » ({money(base)})'
    else:
        base=amounts['depenses']
        scope='toutes les charges saisies'
    saved=base*float(rates[0].replace(',','.'))/100
    text=f"Si {scope} diminuent de {rates[0]} %, l’économie serait de {money(saved)} à ventes et coûts de vente constants."
    if amounts['resultat'] is not None:
        text+=f" Le résultat estimé passerait de {money(amounts['resultat'])} à {money(amounts['resultat']+saved)}."
    return text


def dispatch(company, question, today, role, days, history):
    # Une question libre difficile peut être orientée par un modèle connecté.
    # Le seul résultat accepté est le nom d'un calcul autorisé.
    if not online(company):
        return None
    available=list(decisions.TITLES) if role in ('admin','director','manager','analyst') else ['reassort']
    schema=dict(type='object',additionalProperties=False,required=['calcul'],
                properties={'calcul':dict(type='string',enum=available+['inconnu'])})
    tool=dict(name='orienter',description='Choisir un calcul pour la question ou inconnu. '+
              ' '.join(k+' = '+decisions.TITLES[k]+'.' for k in available),input_schema=schema)
    try:
        response=_request([dict(role='user',content=llm.redact(question))],[tool])
        if len(response)!=1:return None
        call=response[0]
        if call['type']!='tool_use' or call['name']!='orienter' or set(call['input'])!={'calcul'}:return None
        key=call['input']['calcul']
        if key not in available:return None
    except (OSError,HTTPException,ValueError,KeyError,TypeError,AttributeError,IndexError):
        return None
    return run(company,question,today,role,days,history,remote=key)


def run(company, question, today, role, days, history,remote=None,local_only=False):
    q=normalize(question).strip(' ?!.')
    last=history[-1]['agent'] if follow(q,history) else {}
    variation=decision_brief.scenario(q,history)
    decision=remote or decisions.detect(q,last)
    query=q
    if decision and decision==last.get('decision') and not decisions.detect(q):
        query=last.get('subject','')+' '+q
        if decision=='reassort' and re.search(r'\d+ jours?',q):
            query=q
    period_q=q
    if decision=='reassort':
        period_q=re.sub(r'\b\d+ (?:prochains? )?jours?\b','',q,count=1)
    if last.get('rate') and re.fullmatch(r'(?:et |avec |plutot |a )*(?:\d+(?:[.,]\d+)?)\s*%',q):
        scope=(' uniquement du poste '+normalize(last['category'])) if last.get('category') else ''
        q='reduire les charges'+scope+' de '+re.search(r'\d+(?:[.,]\d+)?',q)[0]+' %'
    try:
        pair=decisions.month_pair(period_q,today)
        if pair:
            prior_end,start,end=pair
        else:
            start,end=question_period(period_q,today,days)
        # Une relance thématique sans date conserve la fenêtre explicite précédente,
        # sauf si la sélection du tableau de bord a changé entre les deux messages.
        if (not pair and last.get('dashboard_days')==days and last.get('explicit')
                and question_period(period_q,today,days-1 if days>=3660 else days+1)!=(start,end)):
            start,end=date.fromisoformat(last['start']),date.fromisoformat(last['end'])
            if last.get('pair'):
                prior_end=date.fromisoformat(last['pair'])
                pair=prior_end,start,end
    except (ValueError,OverflowError):
        return dict(answer='Précisez une période passée valide, par exemple « sur 30 jours ».',source='Période à préciser',mode='agent',period_days=None)
    a=Analysis(company,start,end,today,role)
    if pair:
        from .kpis import compute_kpis
        a.old=compute_kpis(company,prior_end,a.days)
        a.pair=prior_end.isoformat()
        a.notes.append(f'Comparaison des {a.days} premiers jours de chaque mois, dans l’ordre chronologique. Les autres jours sont exclus.')
    if variation:
        if 'charges' not in a.allowed:
            return dict(answer='Cette simulation nécessite un accès aux données financières.',source='Droits du compte',mode='agent',period_days=a.days)
        if re.search(r'\b(?:seul\w*|uniquement|produit\w*|article\w*|canal|whatsapp|comptoir|b2b|contrats?|hors|sauf|reference\w*|categorie|sur le|sur la|chez)\b',q):
            return dict(answer='Cette simulation porte sur toutes les ventes. Précisez une hypothèse globale, par exemple « Et si les prix augmentent de 5 % ? ».',source='Périmètre à préciser',mode='agent',period_days=a.days)
        a.data.update(ventes={},charges={})
        sim=decision_brief.simulate(a,*variation)
        return finish(a,company,days,today,['charges'],'Simulation locale',sim)
    if decision:
        restricted=decision not in ('reassort','canaux') or (decision=='canaux' and re.search('rentab|marge|gagn|benefic|profit|rapport|lucrati|perte|deficit',query))
        if restricted and 'charges' not in a.allowed:
            return dict(answer='Cette analyse nécessite des droits financiers ou commerciaux supplémentaires.',source='Droits du compte',mode='agent',period_days=a.days)
        decisions.apply(a,decision,query)
        mode='Orientation connectée · calculs locaux' if remote else 'Agent local'
        return finish(a,company,days,today,[decisions.TOOLS[decision]],mode,decision=decision,subject=query[:240])
    targets=focus(q)
    if '%' in q and re.search(r'\b(?:ventes?|ca|prix|volume|revenus?|marge|chiffre d.affaires?)\b',q) and not re.search(r'\b(?:charges?|depenses?)\b',q):
        return dict(answer='Précisez une hypothèse globale avec un taux et un sens, par exemple « Et si les prix augmentent de 5 % ? ».',source='Hypothèse à préciser',mode='agent',period_days=a.days)
    if not targets and '%' in q and re.search(r'\b(?:redui|diminu|baiss|economis)',q):
        targets=['charges']
        q='charges du poste '+q
    if follow(q,history) and not targets and not re.search(GENERAL,q):
        targets=history[-1]['agent'].get('focus',[])
    if set(targets)-a.allowed:
        return dict(answer='Certaines analyses demandées sont réservées aux profils autorisés.',source='Droits du compte',mode='agent',period_days=a.days)
    sales=a.inspect('ventes')
    a.show_channels="canaux" in targets
    a.expense_focus=bool(re.search(r'\b(?:depenses?|charges?|frais)\b',q) and
                         not re.search('resultat|profit|marge|rentabil|deficit|benefice',q))
    wanted=set(targets)
    if not wanted or re.search(GENERAL,q):
        wanted=a.allowed.copy()
    elif 'ventes' in wanted:
        wanted.update({'produits','canaux','clients'})
        if (sales.get('effet_volume') or 0)<0:
            wanted.add('stocks')
    elif 'charges' in wanted and re.search(r'marge|profit|rentabilite',q):
        wanted.add('produits')
    mode='Agent local'
    order=[]
    if not local_only and online(company) and '%' not in q and not pair:
        try:
            order=plan(a,llm.redact(question))
            mode='Agent connecté · calculs locaux'
        except (OSError,HTTPException,ValueError,KeyError,TypeError,AttributeError,IndexError):
            mode='Agent local · service IA indisponible'
    for key in TOOLS:
        if key in wanted and key in a.allowed:
            a.inspect(key)
    # Relance de durée après une simulation, sans reprendre les anciens montants.
    scenario_query=q
    if last.get('rate') and not focus(q) and '%' not in q and not re.search(GENERAL,q):
        scope_change=re.sub(r'\b(?:et|sur|pour|le|la|les|du|des|en|de|un|une|poste|categorie)\b',' ',q)
        scope_change=' '.join(scope_change.split())
        if scope_change and not re.search(r'\d|jours?|hier|mois|annee|semaine|trimestre|aujourd',scope_change):
            scenario_query='reduire uniquement les charges du poste '+scope_change+' de '+last['rate']+' %'
    if scenario_query==q and last.get('rate') and not focus(q) and '%' not in q and not re.search(GENERAL,q):
        scope=(' uniquement du poste '+normalize(last['category'])) if last.get('category') else ''
        scenario_query='reduire les charges'+scope+' de '+last['rate']+' %'
    scenario=simulation(scenario_query,a)
    rate=re.search(r'([0-9]+(?:[.,][0-9]+)?)\s*%',scenario_query) if scenario.startswith('Si ') else None
    limitations={
        'stocks': ('État des stocks','Vérifiez les quantités dans la page Stocks.'),
        'charges': ('Marge et dépenses','Vérifiez les coûts unitaires et les dépenses de la période.'),
        'produits': ('Produits','Contrôlez le détail des ventes par produit.'),
        'clients': ('Clients','Vérifiez les ventes rattachées à des clients sur les deux périodes.'),
        'prevision': ('Prévision','Consultez les conditions de validation dans Prévisions.'),
    }
    for key in targets:
        if key in limitations and not any(c['key']==key for c in a.cards):
            title,action=limitations[key]
            if key=='stocks' and a.data[key].get('suivis'):
                finding='Aucune référence suivie n’atteint son seuil de réapprovisionnement.'
            elif key=='stocks' and end!=today:
                finding='Le stock actuel ne décrit pas la période passée.'
            elif key=='clients':
                finding='Les deux périodes ne comportent pas assez d’acheteurs identifiés pour mesurer les retours.'
            elif key=='produits' and a.data[key].get('coherent') is False:
                finding='Le détail des produits ne correspond pas au journal des ventes. Le classement est suspendu.'
            else:
                finding=title+' · Données insuffisantes pour conclure sur cette période.'
            a.card(key,45,finding,action)
            a.cards[-1]['title']=title
    def priority(c):
        k=c['key']
        return (a.show_channels and k=="canaux", k in targets, c['rank']>=105, c['rank']>=85, -order.index(k) if k in order else -100, c['rank'])
    a.cards.sort(key=priority,reverse=True)
    return finish(a,company,days,today,targets,mode,scenario,rate)


def finish(a,company,days,today,targets,mode,scenario='',rate=None,decision='',subject=''):
    start,end=a.now['start'],a.now['end']
    period=f"{start:%d/%m/%Y} – {end:%d/%m/%Y}"
    previous=f"{a.old['start']:%d/%m/%Y} – {a.old['end']:%d/%m/%Y}"
    if getattr(a,'pair','') or end!=today or a.days!=company.period_days:
        a.notes.append('Les liens ouvrent les pages avec la période du tableau de bord. Cette question ne modifie pas la sélection.')
    primary=decision or (a.cards[0]['key'] if a.cards else '')
    next_steps={
        'charges':['Quel est mon seuil de rentabilité ?', 'Quels produits ont la plus forte marge brute ?'],
        'equilibre':['Et si je réduis mes charges de 10 % ?', 'Quels produits génèrent le plus de marge ?'],
        'canaux':['Quel canal a le meilleur taux de marge ?', 'Quels clients relancer en priorité ?'],
        'relance':['Quel canal explique la variation du CA ?', 'Quels produits dois-je commander pour 14 jours ?'],
        'fiabilite':['Pourquoi mon chiffre d’affaires varie ?', 'Quel est mon seuil de rentabilité ?'],
        'produits':['Que commander pour les 14 prochains jours ?', 'Quel canal génère le plus de marge brute ?'],
    }
    prompts=next_steps.get(primary,['Quels clients relancer en priorité ?', 'Mes prévisions sont-elles fiables ?'])
    brief=None
    if not scenario and not decision:
        brief=decision_brief.breakdown(a,primary)
        if brief and brief.get('expense'):
            prompts=['Et si je réduis mes charges de 10 % ?', 'Quel est mon seuil de rentabilité ?']
        elif brief and primary=='charges':
            prompts=['Et si le volume des ventes augmente de 10 % ?', 'Quel canal explique la variation du CA ?']
    if getattr(a,'whatif',None):
        prompts=['Et à 5 % ?', 'Quel est mon seuil de rentabilité ?']
    if scenario and rate:
        prompts=['Quel est mon seuil de rentabilité ?', 'Quelles sont mes priorités ?']
    if 'charges' not in a.allowed:
        prompts=['Pourquoi mon chiffre d’affaires varie ?', 'Que commander pour les 14 prochains jours ?']
    report=dict(brief=brief,whatif=getattr(a,'whatif',''),factor=getattr(a,'factor',0),period=period,previous=previous,focus=targets,rows=a.rows,cards=a.cards,pair=getattr(a,'pair',''),
                decision=decision,subject=subject,heading='Simulation' if scenario else decisions.TITLES.get(decision,'Analyse de performance'),
                suggestions=prompts,table_title=getattr(a,'table_title',''),
                start=start.isoformat(),end=end.isoformat(),dashboard_days=days,explicit=(bool(getattr(a,'pair','')) or a.days!=days or end!=today),
                rate=rate[1] if rate else '',category=getattr(a,'scenario_category',''),
                notes=a.notes,tools=[TOOLS[k][0] for k in a.data],scenario=scenario)
    lines=[f'Période étudiée · {period}',f'Période précédente · {previous}']
    if scenario:
        lines.append('Simulation · '+scenario)
    if brief:
        lines.extend([brief['title'],brief['detail']])
        lines.extend(row['label']+' · '+row['value'] for row in brief['entries'])
        lines.extend(brief['steps'])
        lines.append(brief['formula'])
    if report['table_title']:lines.append(report['table_title'])
    lines.extend(f'{name} · {before} → {after} ({delta})' for name,before,after,delta in a.rows)
    for card in a.cards:
        lines.extend([card['title']+' · '+card['finding'],'Action proposée · '+card['action']])
    lines.extend(a.notes)
    return dict(answer='\n'.join(lines),agent=report,source=f'{company.name} · {mode}',mode='agent',period_days=a.days)
