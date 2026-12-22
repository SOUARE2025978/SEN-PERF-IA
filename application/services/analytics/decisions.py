"""Questions de décision. L'interprétation choisit un calcul, jamais une valeur."""
import math
import re
from functools import lru_cache

from django.db.models import Count, F, Sum
from apps.core.models import SaleLine
from .assistant_engine import money, normalize

TITLES = {
    'equilibre': 'Seuil de rentabilité',
    'relance': 'Clients à revoir',
    'reassort': 'Besoins de stock',
    'produits': 'Marge par produit',
    'canaux': 'Comparaison des canaux',
    'fiabilite': 'Fiabilité de la prévision',
}
TOOLS = dict(equilibre='charges',relance='clients',reassort='stocks',
             produits='produits',canaux='canaux',fiabilite='prevision')
EXAMPLES = {
    'equilibre': ['comment sortir du rouge','combien faut il vendre pour couvrir mes frais','a quel niveau je couvre mes charges','mon activite perd de l argent','comment atteindre le point mort','je veux redevenir rentable','quel ca pour etre a l equilibre','seuil de rentabilite'],
    'relance': ['qui relancer en premier','qui ne commande plus','retrouver les clients inactifs','quels clients ont disparu','qui a arrete de commander','mes clients a reconquerir','quels acheteurs recuperer'],
    'reassort': ['quelles quantites recommander','que faut il racheter','que commander en premier','quel article faut il reapprovisionner','eviter une rupture de stock','quels produits dois je commander','preparer mon reassort'],
    'produits': ['quels articles me rapportent le plus','produits les plus rentables','classement par marge des produits','produits a forte marge','quelles references degagent du profit'],
    'canaux': ['quels canaux rapportent le plus','ou je gagne le plus par canal','rentabilite par canal de vente','quel circuit de vente rapporte le plus'],
    'fiabilite': ['peut on se fier aux previsions','est ce que la prediction est fiable','quelle est la precision du modele','puis je faire confiance aux projections','fiabilite des previsions'],
}

@lru_cache(maxsize=1)
def index():
    # Uniquement des exemples génériques, sans données métier ni conversation.
    from sklearn.feature_extraction.text import TfidfVectorizer
    keys, phrases = zip(*[(key,p) for key,examples in EXAMPLES.items() for p in examples])
    vec=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),sublinear_tf=True)
    return vec,vec.fit_transform(phrases),keys

def nearest(q):
    if not 10<=len(q)<=155 or not re.search(r'command|marge|rapport|rouge|relan|chiffre|vend|equilib|previ|frais|rentab|client|profit|argent|ruptur|stoc|perte|acheteur|rachet|model|article|canal|reass',q):
        return ''
    try:
        vec,matrix,labels=index()
    except ImportError:
        return ''
    scores=(matrix @ vec.transform([q]).T).toarray().ravel()
    ranked=sorted(((max(float(v) for v,k in zip(scores,labels) if k==key),key)
                   for key in EXAMPLES),reverse=True)
    return ranked[0][1] if ranked[0][0]>=0.64 and ranked[0][0]-ranked[1][0]>=0.15 else ''

def detect(q, previous=None):
    """Un suivi elliptique reprend le sujet, jamais les résultats."""
    if '%' in q:
        return ''
    if re.search(r'\b(?:fiabil\w*|fiable\w*|erreur\w*|precision|confiance|fier|wape|mae|mape)\b',q) and re.search('previ|predic|project|model|wape|mape',q):
        return 'fiabilite'
    if re.search(r'\b(?:reappro\w*|reassort\w*|ravitaill\w*|commander|racheter|couverture de stock)\b',q) and not re.search('client|acheteur|commande moyenne',q):
        return 'reassort'
    if re.search(r'relan[cs]|reconquer|reconqu|inactif|ne (?:command|revien|achet)\w* plus|sans achat|perdus|a recuperer',q) and re.search('clients?|acheteurs?|qui |comptes?',q):
        return 'relance'
    profit=re.search(r'marge|rapport|rentab|benefic|profit|gagn|lucrati|perte|deficit',q)
    if re.search(r'\b(?:produits?|articles?|references?|sku)\b',q) and profit:
        return 'produits'
    if re.search(r'\b(?:canaux|canal|circuit|mode de vente|types? de ventes?|whats?app|comptoir|b2b|contrats?[- ]cadres?|commercial terrain)\b',q) and (profit or re.search(r'compar|versus| vs |entre |lequel|detaill|et (?:sur|pour) ',q)):
        return 'canaux'
    if re.search(r'seuil de rentab|point mort|equilibre|couvrir (?:\w+ )?(?:charges|frais|depenses|pertes)|perd\w* de l.argent|sors? du rouge|sortir du rouge|combien (?:\w+ ){0,3}vendre|(?:etre|devenir|rester|redevenir) rentable|resorber (?:\w+ )?deficit|combler (?:\w+ )?deficit',q):
        return 'equilibre'
    if previous and previous.get('decision') in TITLES and re.fullmatch(
        r'(?:et )?(?:(?:sur|pour|avec|pendant|en|les|le|la|du|au|dernier|derniere|derniers|prochains|jours?|mois|hier|ce|cette|semaine|annee|trimestre|taux|marge|total|valeur|en pourcentage|[0-9/]+|janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre) *)+',q):
        return previous['decision']
    if re.search(r'\b(?:variation|explique|baisse|chute|recul|augmente|montant|total|combien de clients|meilleurs? clients?|meilleurs? produits?)\b',q):
        return ''
    if re.search(r'\b(?:stock|vente|ventes|commandes|ca|chiffre d.affaires)\b',q) and not re.search('rouge|couvrir|frais|reappro|rentab|ruptur|marge|rapport',q):
        return ''
    return nearest(q)

def percent(value):
    return f'{value:.1f}'.replace('.',',')+' %'

def add(a, key, text, action):
    a.card(TOOLS[key],150,text,action)
    a.cards[-1]['title']=TITLES[key]

def equilibre(a,q):
    a.inspect('charges')
    k=a.now
    if not k['result_ready'] or k['revenue']<=0:
        return add(a,'equilibre','Le seuil reste indéterminé. Il faut des ventes avec leurs coûts historiques et des dépenses saisies.',
                   'Vérifiez les coûts et complétez les charges de la période.')
    margin,charge,result=k['margin'],k['expenses'],k['estimated_result']
    a.notes.append('Simulation à taux de marge brute constant. Toutes les dépenses saisies sont supposées fixes sur la période. Séparez les charges variables avant de fixer un objectif.')
    if margin<=0:
        return add(a,'equilibre',f'La marge brute est de {money(margin)}. À ce taux, une hausse des volumes ne peut pas financer les charges.',
                   'Vérifiez les coûts et les prix des références à marge nulle ou négative.')
    target=math.ceil(charge*k['revenue']/margin)
    delta=target-k['revenue']
    text=(f'Le seuil estimé sur {a.days} jours est de {money(target)}, avec une marge brute de {percent(k["margin_rate"])}. ')
    if result<0:
        orders=math.ceil(-result*k['orders']/margin)
        text+=f'Le déficit de {money(-result)} correspond à {money(delta)} de CA supplémentaire à ce taux.'
        action=f'Évaluez la capacité à obtenir {orders} commandes supplémentaires au panier moyen de {money(k["avg_basket"])}. Comparez cet effort avec une réduction des charges de {money(-result)}.'
    else:
        text+=f'Le CA dépasse ce seuil de {money(-delta)}.' if delta<0 else 'Le CA atteint le seuil.'
        action=f'Surveillez la marge brute et les charges. Une hausse des charges de {money(result)} absorberait le résultat estimé.' if result>0 else 'Vérifiez les frais encore à comptabiliser.'
    if a.old['result_ready']:
        previous=a.old
        text+=f' Depuis la période précédente, la marge brute a varié de {money(margin-previous["margin"])} et les dépenses de {money(charge-previous["expenses"])}.'
    add(a,'equilibre',text,action)

def relance(a,q):
    def groups(k):
        return {r['customer_id']:r for r in a.sales(k).filter(customer__company=a.company)
                .values('customer_id','customer__code').annotate(total=Sum('total'),n=Count('id')).order_by()}
    old,now=groups(a.old),groups(a.now)
    if not old or not now:
        return add(a,'relance','Deux périodes avec des ventes rattachées à des clients sont nécessaires.',
                   'Rapprochez les codes clients des ventes avant de lancer les relances.')
    missing=sorted((old[i] for i in old.keys()-now.keys()),key=lambda r:(-r['total'],r['customer__code']))
    a.notes.append('Classement par CA antérieur décroissant. Les ventes anonymes sont exclues. Une absence de commande ne prouve pas la perte du client.')
    if not missing:
        return add(a,'relance','Tous les clients identifiés de la période précédente sont revenus.',
                   'Vérifiez maintenant les diminutions de panier moyen.')
    top=missing[:5]
    for r in top:
        a.metric(r['customer__code'],r['total'],0)
    amount=sum(r['total'] for r in top)
    add(a,'relance',f'{len(missing)} clients sur {len(old)} n’ont pas racheté. Les {len(top)} premiers du classement représentaient {money(amount)} sur la période précédente.',
        f'Commencez par {top[0]["customer__code"]} ({money(top[0]["total"])}, {top[0]["n"]} commande(s)). Vérifiez la fréquence habituelle et les éventuelles ruptures avant de le contacter. Mesurez les commandes revenues sur {a.days} jours.')

def lines(a,k):
    sales=a.sales(k)
    items=SaleLine.objects.filter(sale__in=sales,product__company=a.company)
    # Toute vente doit être justifiée par ses lignes pour classer les produits.
    details={r['sale_id']:r for r in items.values('sale_id').annotate(
        ca=Sum(F('quantity')*F('unit_price')),cost=Sum(F('quantity')*F('unit_cost'))).order_by()}
    for i,t,c in sales.values_list('id','total','cost_total').iterator():
        if i not in details or abs(details[i]['ca']-t)>0.01 or abs(details[i]['cost']-c)>0.01:
            return None
    return items

def reassort(a,q):
    span=re.search(r'\b(\d+) (?:prochains? )?jours?\b',q)
    horizon=int(span[1]) if span else 14
    if not 1<=horizon<=90 or a.now['end']!=a.today:
        return add(a,'reassort','La couverture demande un inventaire actuel et un horizon de 1 à 90 jours.',
                   'Indiquez par exemple « Que commander pour couvrir 14 jours ? ».')
    if a.now['quality']['sales_days']<max(1,a.days*0.5):
        return add(a,'reassort','Moins de la moitié des jours présentent des ventes. Le rythme est trop incertain pour proposer une quantité.',
                   'Vérifiez la couverture du journal et les jours de fermeture.')
    items=lines(a,a.now)
    if items is None or not a.now['orders']:
        return add(a,'reassort','Les lignes de ventes sont absentes ou ne concordent pas avec les factures.',
                   'Vérifiez les références et les quantités avant de calculer les besoins.')
    qty=dict(items.values('product_id').annotate(n=Sum('quantity')).order_by().values_list('product_id','n'))
    stock=a.company.stocks.filter(product__company=a.company,product__active=True).select_related('product')
    seen=set()
    needs=[]
    for s in stock:
        seen.add(s.product_id)
        n=qty.get(s.product_id,0)
        if n<=0: continue
        target=max(s.min_quantity,math.ceil(n*horizon/a.days))
        gap=max(0,target-s.quantity)
        if gap:
            needs.append((s.quantity*a.days/n,-gap,s.product.sku,s.product.name,s.quantity,target,s.product.unit))
    if not seen or not seen.intersection(qty):
        return add(a,'reassort','Aucun article vendu ne dispose d’un inventaire rapproché.',
                   'Importez les stocks avec les mêmes références que les ventes.')
    a.notes.append(f'Scénario sur {horizon} jours. Cible = maximum du seuil et des quantités vendues sur {a.days} jours ramenées à {horizon} jours, arrondies au supérieur. Hors commandes en cours et délais. Les ruptures peuvent masquer une partie de la demande.')
    omitted=len(set(qty)-seen)
    if omitted: a.notes.append(f'{omitted} référence(s) vendue(s) sans inventaire actif rapproché.')
    if not needs:
        return add(a,'reassort',f'Aucun manque calculé sur {horizon} jours parmi les produits vendus et suivis.',
                   'Vérifiez les articles sans vente et les arrivages prévus avant de commander.')
    needs.sort()
    a.table_title='Stock actuel → cible · complément estimé'
    a.custom_rows=[[sku+' · '+name,str(stock),str(target),'+'+str(-gap)] for cover,gap,sku,name,stock,target,unit in needs[:5]]
    cover,gap,sku,name,stock,target,unit=needs[0]
    add(a,'reassort',f'{len(needs)} références sous la cible à {horizon} jours. Priorité à {name} ({sku}), avec {str(round(cover,1)).replace(".",",")} jour(s) de couverture estimée.',
        f'Vérifiez le stock et les livraisons attendues avant de prévoir un complément de {-gap} unité(s) de vente pour {sku}'+(f' ({unit}).' if unit else '.'))


def rank(a,key,old,current,rate=False,low=False):
    values=[(v,k) for k,v in current.items() if v is not None]
    if not values:
        return add(a,key,'Aucun montant comparable disponible.','Vérifiez les ventes et les coûts historiques.')
    values.sort(key=lambda pair:(pair[0] if low else -pair[0],pair[1]))
    best,label=values[0]
    fmt=percent if rate else money
    for value,name in values[:5]:
        if rate and old.get(name) is not None:
            d=value-old[name]
            a.rows.append([name,fmt(old[name]),fmt(value),f'{d:+.1f} points'.replace('.',',')])
        else:
            a.metric(name,old.get(name),value,fmt)
    unit='Taux de marge sur le CA' if rate else 'Marge brute'
    detail=f'{unit} {"la plus basse" if low else "la plus élevée"}' if not rate else f'{unit} {"le plus bas" if low else "le plus élevé"}'
    if len(values)==1:
        detail=unit
    text=f'{detail} pour « {label} » avec {fmt(best)}.'
    if len(values)>1:
        second=values[1]
        text+=f' « {second[1]} » suit avec {fmt(second[0])}.'
    action=('Contrôlez les coûts et les remises avant de poursuivre ces ventes.' if best<=0 or low else
            'Vérifiez les volumes et les frais spécifiques avant de privilégier cette activité.')
    a.notes.append('Marge brute = ventes moins coûts historiques des unités vendues. Le taux divise cette marge par le CA. Les frais communs ne sont pas répartis. Au plus cinq résultats sont affichés.')
    add(a,key,text,action)

def produits(a,q):
    def groups(k):
        if k['quality']['cost_checks'] or not k['orders']:return {}
        items=lines(a,k)
        if items is None:return {}
        return {r['product__sku']+' · '+r['product__name']:r for r in
                items.values('product__sku','product__name').annotate(
                   ca=Sum(F('quantity')*F('unit_price')),cost=Sum(F('quantity')*F('unit_cost'))).order_by()}
    old,now=groups(a.old),groups(a.now)
    if not now:
        return add(a,'produits','Classement suspendu. Les ventes, les coûts historiques ou le rapprochement des factures sont incomplets.',
                   'Contrôlez les quantités, les prix et les coûts des lignes vendues.')
    if not old:a.notes.append('Comparaison précédente indisponible ou incomplète.')
    rate=bool(re.search('taux|pourcentage|proportion',q))
    def measure(rows):
        return {k:(float((v['ca']-v['cost'])*100/v['ca']) if v['ca'] else None) if rate else v['ca']-v['cost'] for k,v in rows.items()}
    rank(a,'produits',measure(old),measure(now),rate,bool(re.search('pire|moins|faible|perte|deficit|negati',q)))

def canaux(a,q):
    def groups(k):
        return {r['channel']:r for r in a.sales(k).values('channel').annotate(ca=Sum('total'),cost=Sum('cost_total'),n=Count('pk')).order_by()}
    old,now=groups(a.old),groups(a.now)
    if not now:return add(a,'canaux','Aucune vente terminée sur la période.','Vérifiez les dates et les canaux importés.')
    named=set()
    words=set(re.findall('[a-z0-9]+',q))
    for channel in now.keys() | old.keys():
        tokens=set(re.findall('[a-z0-9]+',normalize(channel)))-{'de','sur','par','en','le','la','les','vente','ventes','du','des','et','a','professionnel','commercial','portail'}
        if (tokens & words) or ('contrat' in tokens and 'contrats' in words): named.add(channel)
    if (len(named)<2 and re.search(r'\b(?:vs|versus)\b',q)) or (len(named)==1 and re.search(r'\bet\b',q[3:]) and re.search('compar|entre ',q)):
        return add(a,'canaux','La comparaison demande deux canaux identifiables.', 'Canaux enregistrés · '+', '.join(sorted(now)[:10]))
    if not named and not re.search('canal|canaux|circuit|types? de vente|mode de vente',q):
        return add(a,'canaux','Canal non identifié dans les ventes.', 'Canaux enregistrés · '+', '.join(sorted(now)[:10]))
    if named:
        missing=named-now.keys()
        if missing:a.notes.append('Aucune vente actuelle pour '+', '.join(sorted(missing))+' sur la période. Comparaison limitée.')
        old={k:v for k,v in old.items() if k in named}
        now={k:v for k,v in now.items() if k in named}
    if not now:return add(a,'canaux','Aucune vente terminée pour ce canal sur la période.', 'Vérifiez les dates des dernières commandes.')
    if re.search('rentab|marge|gagn|benefic|profit|rapport|lucrati|perte|deficit',q):
        if a.now['quality']['cost_checks']:
            return add(a,'canaux','Les coûts incomplets empêchent la comparaison des marges.','Vérifiez les coûts historiques des ventes.')
        rate=bool(re.search('taux|pourcentage|rentab|proportion',q)) and 'marge brute' not in q or 'taux' in q
        def measure(rows):
            return {k:(float((v['ca']-v['cost'])*100/v['ca']) if v['ca'] else None) if rate else v['ca']-v['cost'] for k,v in rows.items()}
        return rank(a,'canaux',measure(old) if not a.old['quality']['cost_checks'] else {},measure(now),rate,bool(re.search('pire|moins|faible|perte|deficit',q)))
    ordered=sorted(now,key=lambda k:(-now[k]['ca'],k))
    for k in ordered[:8]:
        a.metric(k,old.get(k,{}).get('ca'),now[k]['ca'])
    k=ordered[0]
    text=f'« {k} » réalise {money(now[k]["ca"])} sur {now[k]["n"]} commande(s).'
    if len(ordered)>1:
        other=ordered[1]
        text+=f' L’écart avec « {other} » est de {money(now[k]["ca"]-now[other]["ca"])} de CA.'
    if 'charges' in a.allowed and not a.now['quality']['cost_checks']:
        a.notes.extend([f'{name} · Marge brute de {money(now[name]["ca"]-now[name]["cost"])}.' for name in ordered[:8]])
    add(a,'canaux',text,'Comparez les paniers et les frais de livraison avant de déplacer les moyens commerciaux.')

def fiabilite(a,q):
    current=a.inspect('prevision')
    if not current:
        return add(a,'fiabilite','Aucune projection testée et à jour sur cette sélection.',
                   'Choisissez au moins 30 jours sur le tableau de bord et vérifiez les jours sans vente.')
    card=a.cards.pop()
    card['title']=TITLES['fiabilite']
    card['rank']=150
    a.cards.append(card)

def apply(a,key,q):
    handlers=dict(equilibre=equilibre,relance=relance,reassort=reassort,produits=produits,canaux=canaux,fiabilite=fiabilite)
    a.data.setdefault('ventes',{})
    handlers[key](a,q)
    a.cards.sort(key=lambda c:-c['rank'])
    a.data.setdefault(TOOLS[key],{})
    if hasattr(a,'custom_rows'):
        a.rows=a.custom_rows
    a.notes.append('Seules les ventes terminées de l’entreprise active sont prises en compte.')



def month_pair(q,today=None):
    import calendar
    from datetime import date,timedelta
    from .question_period import MONTHS
    if not re.search(r'\b(?:compar\w*|contre|versus|vs|entre|rapport a|evolution|ecart)\b',q):
        return None
    months=re.findall(r'\b('+'|'.join(MONTHS)+r')\b(?:\s+(\d{4}))?',q)
    if len(months)!=2:return None
    if today is None:return True
    if re.search(r'\b\d{1,2}(?:er)?\s+(?:'+'|'.join(MONTHS)+r')\b',q):
        raise ValueError
    intervals=[]
    for name,year in months:
        m=MONTHS.index(name)+1
        y=int(year or months[1][1] or months[0][1] or (today.year-int(m>today.month)))
        first=date(y,m,1)
        if first>today or y<1900:raise ValueError
        last=min(today,date(y,m,calendar.monthrange(y,m)[1]))
        intervals.append((first,last))
    (old,_),(new,_)=sorted(intervals)
    if old==new:raise ValueError
    span=timedelta(days=min(b.day for a,b in intervals)-1)
    return old+span,new,new+span
