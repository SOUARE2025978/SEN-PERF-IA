"""Mesurer les leviers de résultat et les hypothèses sans modifier les registres."""
import math
import re
from django.db.models import Count, Sum
from .assistant_engine import money

def rate(v):
    return f"{v:.1f} %".replace('.',',')

def signed(v):
    return ('+' if v>0 else '')+money(v)

def channels(a):
    def totals(k):
        return {r['channel']:r for r in a.sales(k).values('channel').annotate(
            revenue=Sum('total'),cost=Sum('cost_total'),n=Count('pk')).order_by()}
    before,now=totals(a.old),totals(a.now)
    empty={'revenue':0,'cost':0,'n':0}
    rows=[]
    for label in sorted(before.keys()|now.keys()):
        old=before.get(label,empty)
        cur=now.get(label,empty)
        revenue=float(cur['revenue']-old['revenue'])
        rows.append(dict(label=label or 'Canal non renseigné',revenue=revenue,
            margin=revenue-float(cur['cost']-old['cost']),old=old['n'],now=cur['n']))
    return rows

def expense_changes(a):
    def by_category(k):
        return dict(a.company.expenses.filter(date__range=(k['start'],k['end']))
                    .values('category').annotate(s=Sum('amount')).order_by().values_list('category','s'))
    before,after=by_category(a.old),by_category(a.now)
    return {label:float(after.get(label,0)-before.get(label,0)) for label in sorted(before.keys()|after.keys())}


def expense_brief(a):
    if 'charges' not in a.allowed or not all(k['quality']['expense_count'] for k in (a.old,a.now)):
        return
    changes=expense_changes(a)
    ranked=sorted(changes.items(),key=lambda pair:-abs(pair[1]))
    if not ranked or not ranked[0][1]:return
    delta=a.now['expenses']-a.old['expenses']
    if len(ranked)>6:
        ranked=ranked[:5]+[('Autres postes',sum(v for _,v in ranked[5:]))]
    scale=max(abs(v) for _,v in ranked)
    name,value=ranked[0]
    detail=f"Les dépenses passent de {money(a.old['expenses'])} à {money(a.now['expenses'])}. Le plus grand écart par poste concerne « {name} » ({signed(value)})."
    entries=[dict(label=n,value=signed(v),amount=round(v,2),width=round(abs(v)*100/scale,2)) for n,v in ranked if v]
    return dict(title='Variation des dépenses · '+signed(delta),detail=detail,entries=entries,expense=True,
                formula='À droite, les dépenses augmentent. À gauche, elles diminuent. Un poste absent est compté à zéro dans le registre.',
                steps=[f'Contrôlez les dates et les justificatifs du poste « {name} ». Distinguez les frais récurrents et les paiements exceptionnels avant de réviser le budget.'])


def breakdown(a,primary):
    if primary=='charges' and getattr(a,'expense_focus',False):
        return expense_brief(a)
    old,k=a.old,a.now
    if not old['orders'] or not k['orders'] or old['revenue']<=0 or k['revenue']<=0:return
    financial=primary=='charges' and 'charges' in a.allowed and old['result_ready'] and k['result_ready']
    if financial:
        # Décomposition additive exacte, les dépenses sont comptées avec leur signe économique.
        effect_ca=(k['revenue']-old['revenue'])*old['margin']/old['revenue']
        effect_rate=k['margin']-old['margin']-effect_ca
        components=[('Chiffre d’affaires',effect_ca),('Taux de marge',effect_rate),
                    ('Dépenses',old['expenses']-k['expenses'])]
        delta=k['estimated_result']-old['estimated_result']
        label='du résultat estimé'
        formula='Effet du CA au taux de marge initial, puis effet du taux sur le CA actuel. Une hausse des dépenses réduit le résultat.'
    elif primary in ('ventes','canaux'):
        delta=k['revenue']-old['revenue']
        label='du chiffre d’affaires'
        volume=(k['orders']-old['orders'])*old['avg_basket']
        components=[('Nombre de ventes',volume),('Panier moyen',delta-volume)]
        formula='Le volume est valorisé au panier moyen précédent. L’effet du panier utilise le nombre actuel de ventes.'
    else:return
    absolute=max(abs(v) for _,v in components)
    if not absolute:return
    biggest=min(components,key=lambda x:x[1]) if delta<0 else max(components,key=lambda x:x[1])
    title='Variation '+label+' · '+signed(delta)
    entries=[dict(label=name,value=signed(value),amount=round(value,2),width=round(abs(value)*100/absolute,2)) for name,value in components]
    detail=f'Le principal effet {"défavorable" if delta<0 else "favorable"} vient du facteur « {biggest[0]} » ({signed(biggest[1])}).'
    if delta==0:detail='Les effets se compensent sur la période.'
    if financial and delta<0:
        share=(k['margin']-old['margin'])/delta
        if 0<share<=1:
            detail+=f' La baisse de marge brute représente {rate(share*100)} du recul du résultat.'
    if k['quality']['sales_days']!=old['quality']['sales_days']:
        detail+=f" Vérifiez la couverture du journal, avec {k['quality']['sales_days']} jours de vente contre {old['quality']['sales_days']}."
    steps=[]
    if financial and biggest[0]=='Dépenses':
        delta_exp=expense_changes(a)
        name=(max if delta<0 else min)(delta_exp,key=delta_exp.get)
        steps.append(f'Contrôlez les justificatifs du poste « {name} » ({signed(delta_exp[name])} de dépenses). Isolez les frais exceptionnels.')
    else:
        key='margin' if financial else 'revenue'
        rows=channels(a)
        if rows:
            chosen=(min if delta<0 else max)(rows,key=lambda r:r[key])
            text='la marge brute' if financial else 'le chiffre d’affaires'
            detail+=f" Sur « {chosen['label']} », {text} varie de {signed(chosen[key])} pour {chosen['now']} commandes contre {chosen['old']}."
            if chosen['now']<chosen['old']:
                steps.append(f"Sur « {chosen['label']} », rapprochez les commandes récurrentes des livraisons reportées. L’écart est de {chosen['old']-chosen['now']} commandes.")
            elif chosen[key]<0:
                steps.append(f"Sur « {chosen['label']} », contrôlez les remises et le panier moyen. Les commandes ne reculent pas malgré la baisse en valeur.")
            elif chosen[key]>0:
                steps.append(f"Vérifiez sur « {chosen['label']} » si la progression tient à des commandes récurrentes ou à une opération ponctuelle.")
    if financial:
        if k['loss'] and k['margin']>0:
            required=math.ceil(-k['estimated_result']*k['orders']/k['margin'])
            steps.append(f"À marge moyenne et charges constantes, il faudrait {required} commandes supplémentaires pour couvrir le déficit. Vérifiez la capacité de livraison avant de retenir cette hypothèse.")
        else:
            steps.append(f"Suivez le taux de marge sur CA sur {a.days} jours. Il passe de {rate(old['margin_rate'])} à {rate(k['margin_rate'])}.")
    elif k['avg_basket']<old['avg_basket']:
        steps.append(f"Contrôlez les quantités et les remises. Le panier moyen perd {money(old['avg_basket']-k['avg_basket'])} par commande.")
    return dict(title=title,detail=detail,steps=steps,formula=formula,entries=entries)

def scenario(q,history):
    """Demande explicite uniquement. Une relance peut modifier le même taux."""
    last=(history[-1].get('agent') or {}) if history else {}
    rates=re.findall(r'(\d+(?:[.,]\d+)?)\s*%',q)
    if not rates:return None
    if re.fullmatch(r'(?:et |avec |plutot |a )*\d+(?:[.,]\d+)?\s*%',q):
        kind=last.get('whatif')
        if not kind:return None
    elif re.search(r'\b(?:si|simul\w*|impact|suppos\w*|scenario|hypothese)\b',q):
        if re.search(r'\b(?:charges?|depenses?|frais)\b',q):return None
        if re.search(r"\b(?:prix|tarifs?) (?:d.achat|de revient|fournisseur)",q):kind='couts'
        elif re.search(r'\b(?:prix|tarifs?)\b',q):kind='prix'
        elif re.search(r'\b(?:couts? (?:d.achat|unitaires?|de vente|des ventes))\b',q):kind='couts'
        elif re.search(r'\b(?:volumes?|ventes?|commandes?|quantites?|chiffre d.affaires|ca)\b',q):kind='volume'
        else:return None
    else:return None
    if len(rates)!=1 or q.count('%')!=1:return ('invalid',0)
    value=float(rates[0].replace(',','.'))
    if not 0<value<=100:return ('invalid',0)
    negative=bool(re.search(r'baiss|recul|redui|reduc|diminu|chut|moins|[-−]\s*\d',q))
    positive=bool(re.search(r'augmen|hauss|progress|croiss|plus|gagn|\+\s*\d',q))
    if not negative and not positive:
        if kind!=last.get('whatif'):return ('invalid',0)
        negative=last.get('factor',1)<0
    if negative and positive:return ('invalid',0)
    return kind,-value if negative else value

def simulate(a,kind,factor):
    k=a.now
    if kind not in ('prix','volume','couts'):
        return 'Précisez une seule variation avec son sens et son taux, par exemple « Et si les prix augmentent de 5 % ? ».'
    if not k['result_ready'] or not k['revenue']:
        return 'Simulation suspendue. Vérifiez les ventes, leurs coûts historiques et les dépenses de la période.'
    name,assumption={'volume':('du volume','panier, gamme et coût moyen inchangés'),
        'prix':('des prix de vente','quantités et coûts unitaires constants, sans effet de la demande'),
        'couts':('du coût des ventes','prix et quantités constants')}[kind]
    d=factor/100
    change={'volume':k['margin']*d,'prix':k['revenue']*d,'couts':-(k['revenue']-k['margin'])*d}[kind]
    new=k['estimated_result']+change
    result=(f'Il resterait {money(-new)} de déficit.' if new<0 else
            f'La marge après charges serait de {money(new)}.' if new>0 else 'Le résultat serait à l’équilibre.')
    a.whatif=kind
    a.factor=factor
    a.custom_sim=True
    a.rows=[]
    for label,before,after in [('Chiffre d’affaires',k['revenue'],k['revenue']*(1+d if kind!='couts' else 1)),
                              ('Marge brute',k['margin'],k['margin']+change),('Résultat estimé',k['estimated_result'],new)]:
        a.rows.append([label,money(before),money(after),signed(after-before)])
    a.table_title='Réalisé → scénario · écart en F CFA'
    a.notes.append('Hypothèse sur l’ensemble des ventes. Aucun enregistrement n’a été modifié.')
    return (f'{"Baisse" if factor<0 else "Hausse"} {name} de {rate(abs(factor))} à charges constantes, {assumption}. '
            f'Le résultat passerait de {money(k["estimated_result"])} à {money(new)} ({signed(change)}). {result}')

