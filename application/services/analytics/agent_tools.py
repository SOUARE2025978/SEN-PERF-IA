"""Diagnostics en lecture seule. Le modèle reçoit uniquement les synthèses numériques."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import F, Sum
from django.urls import reverse

from apps.core.models import SaleLine
from .kpis import compute_kpis
from .assistant_engine import money


TOOLS = {
    'ventes': ('Ventes et panier', 'sales'),
    'charges': ('Marge et dépenses', 'finance'),
    'produits': ('Produits', 'products'),
    'clients': ('Clients', 'customers'),
    'canaux': ('Canaux de vente', 'sales'),
    'stocks': ('Stock actuel', 'stocks'),
    'prevision': ('Prévision testée', 'predictions'),
}
PRIVATE = {'charges', 'clients', 'prevision'}


class Analysis:
    def __init__(self, company, start, end, today, role):
        self.company, self.today = company, today
        self.days = (end-start).days+1
        self.now = compute_kpis(company, end, self.days)
        self.old = compute_kpis(company, start-timedelta(days=1), self.days)
        self.allowed = set(TOOLS)
        if role not in ('admin', 'director', 'manager', 'analyst'):
            self.allowed -= PRIVATE
        self.data, self.cards, self.rows = {}, [], []
        self.notes = []

    def inspect(self, key):
        if key not in self.allowed:
            raise ValueError('Analyse non autorisée')
        if key not in self.data:
            self.data[key] = getattr(self, key)()
        return self.data[key]

    def sales(self, k):
        return self.company.sales.filter(status='completed', date__range=(k['start'], k['end']))

    def card(self, key, rank, finding, action):
        title, route = TOOLS[key]
        self.cards.append(dict(key=key, title=title, rank=rank, finding=finding, action=action,
                               url=reverse(route)))

    def metric(self, label, a, b, fmt=money):
        delta = '—'
        if a is not None and b is not None:
            delta = (f'{(b-a)*100/a:+.1f} %'.replace('.', ',') if a > 0 else fmt(b-a)+' (écart)')
        self.rows.append([label, fmt(a) if a is not None else '—', fmt(b) if b is not None else '—', delta])

    def ventes(self):
        a, b = self.old, self.now
        for name, key in [('Chiffre d’affaires','revenue'), ('Ventes','orders'), ('Panier moyen','avg_basket')]:
            self.metric(name, a[key] if a['orders'] else None, b[key] if b['orders'] else None,
                        str if key == 'orders' else money)
        stats = dict(ventes=b['orders'], anciennes_ventes=a['orders'],
                     ca=b['revenue'] if b['orders'] else None, ancien_ca=a['revenue'] if a['orders'] else None)
        if not b['orders'] or not a['orders']:
            missing = 'actuelle' if not b['orders'] else 'précédente'
            self.card('ventes', 100, f'Aucune vente terminée sur la période {missing}. La variation est inconnue.',
                      'Vérifiez les dates, les statuts et la couverture du journal des ventes.')
            return stats
        n, m = a['quality']['sales_days'], b['quality']['sales_days']
        self.notes.append(f'Jours avec ventes sur {self.days} jours, de {n} à {m}. Vérifiez la couverture des imports et les jours d’ouverture.')
        volume = (b['orders']-a['orders'])*a['avg_basket']
        basket = b['orders']*(b['avg_basket']-a['avg_basket'])
        diff = b['revenue']-a['revenue']
        if min(volume, basket) < 0:
            action = ('Comparez les volumes par canal et les achats récurrents.' if volume < basket else
                      'Vérifiez les remises et les quantités par commande pour expliquer la baisse du panier.')
        else:
            action = 'Contrôlez la marge avant de modifier vos tarifs.' if 'charges' in self.allowed else 'Suivez le panier moyen lors de la prochaine comparaison.'
        if not volume and not basket:
            detail = f'CA stable à {money(b["revenue"])}. Le volume et le panier moyen restent inchangés.'
        elif not volume:
            detail = (f'Le CA passe de {money(a["revenue"])} à {money(b["revenue"])} '
                      f'({money(diff)}). À nombre de ventes constant, le panier moyen passe de '
                      f'{money(a["avg_basket"])} à {money(b["avg_basket"])}.')
        else:
            detail = (f'Écart de CA de {money(diff)}. La variation du nombre de ventes représente '
                      f'{money(volume)} au panier initial. Celle du panier représente {money(basket)} au volume actuel.')
        self.card('ventes', 90 if diff < 0 else 35 if min(volume,basket)<0 else 10,
                  detail, action)
        return dict(stats, effet_volume=round(volume), effet_panier=round(basket))

    def charges(self):
        def values(k):
            margin = k['margin'] if k['orders'] and not k['quality']['cost_checks'] else None
            costs = k['expenses'] if k['quality']['expense_count'] else None
            result = margin-costs if None not in (margin,costs) else None
            return costs, margin, result
        old, new = values(self.old), values(self.now)
        for name, a, b in zip(('Dépenses','Marge brute','Résultat estimé'), old, new):
            self.metric(name, a, b)
        costs, margin, result = new
        if self.now['quality']['cost_checks']:
            self.notes.append('Coûts de vente incomplets. La marge et le résultat de la période sont indisponibles.')
        if costs is None:
            self.notes.append('Aucune dépense saisie. Renseignez les charges avant d’estimer le résultat.')
        else:
            def categories(k):
                return dict(self.company.expenses.filter(date__range=(k['start'],k['end'])).values('category')
                            .annotate(v=Sum('amount')).order_by().values_list('category','v'))
            a, b = categories(self.old), categories(self.now)
            if b:
                top = max(sorted(b), key=lambda x: b[x]-a.get(x,0))
                change = b[top]-a.get(top,0)
                if a and change > 0:
                    detail = f'Plus forte hausse des charges saisies pour « {top} », de {money(a.get(top,0))} à {money(b[top])}.'
                else:
                    top = max(b,key=b.get)
                    detail = f'Premier poste de charges enregistré, « {top} » représente {money(b[top])}.'
                if result is not None and result<0:
                    detail=f'Déficit estimé de {money(-result)}. '+detail
                if result is not None and old[2] is not None:
                    detail += f' Le résultat estimé varie de {money(result-old[2])}, avec {money(margin-old[1])} de variation de marge et {money(costs-old[0])} de variation de charges.'
                action='Vérifiez les factures de ce poste et séparez les frais exceptionnels des frais récurrents.'
                if (result is not None and old[2] is not None and result<old[2]
                    and old[1]-margin>max(0,costs-old[0])):
                    def contributions(k):
                        return dict(self.sales(k).values('channel').annotate(
                            v=Sum(F('total')-F('cost_total'))).order_by().values_list('channel','v'))
                    before,after=contributions(self.old),contributions(self.now)
                    drops={c:before.get(c,0)-after.get(c,0) for c in sorted(set(before)|set(after))}
                    if drops and max(drops.values())>0:
                        channel=max(drops,key=drops.get)
                        loss=drops[channel]
                        part=100*(old[1]-margin)/(old[2]-result)
                        if part<=100:
                            detail+=f' La contraction de la marge explique {part:.1f} % du recul du résultat.'.replace('.',',',1)
                        action=(f'Examinez d’abord « {channel} », où la marge brute recule de {money(loss)}. '
                                'Comparez volumes, remises et coûts unitaires sur ce canal puis contrôlez les frais en hausse.')
                self.card('charges', 105 if result is not None and result<0 else 80 if old[0] is not None and costs>old[0] else 25,
                          detail, action)
        return dict(depenses=costs, marge=margin, resultat=result, anciennes_depenses=old[0])

    def clients(self):
        def ids(k):
            return set(self.sales(k).filter(customer__company=self.company).values_list('customer_id',flat=True).distinct())
        a,b = ids(self.old),ids(self.now)
        self.metric('Clients identifiés',len(a) or None,len(b) or None,str)
        if self.old['quality']['anonymous'] or self.now['quality']['anonymous']:
            self.notes.append('Les achats anonymes sont exclus des comparaisons de clientèle.')
        if a and b:
            def amounts(k):
                return dict(self.sales(k).filter(customer__company=self.company).values('customer_id').annotate(v=Sum('total')).order_by().values_list('customer_id','v'))
            previous,current=amounts(self.old),amounts(self.now)
            losses=[previous[i]-current.get(i,0) for i in previous if previous[i]>current.get(i,0)]
            detail=''
            if losses:
                detail=f' {len(losses)} compte(s) en recul cumulent {money(sum(losses))} de baisse avant compensation par les hausses.'
            self.card('clients', 50 if a-b else 15,
                      f'Acheteurs identifiés sur les deux périodes : {len(a&b)} sur {len(a)} précédemment. Sans nouvel achat identifié : {len(a-b)}.'+detail,
                      'Contrôlez leur fréquence habituelle d’achat avant toute relance.' if a-b else 'Examinez les produits achetés à nouveau.')
        elif not b:
            self.notes.append('Aucun acheteur identifié sur la période. Rattachez les ventes aux fiches clients.')
        return dict(identifies=len(b), anciens=len(a), recurrents=len(a&b) if a and b else None)

    def split(self, key):
        def grouped(k):
            sales = self.sales(k)
            if key=='canaux':
                return dict(sales.values('channel').annotate(v=Sum('total')).order_by().values_list('channel','v'))
            lines = SaleLine.objects.filter(sale__in=sales,product__company=self.company)
            amount = F('quantity')*F('unit_price')
            subtotals = dict(lines.values('sale_id').annotate(v=Sum(amount)).values_list('sale_id','v'))
            if any(pk not in subtotals or abs(subtotals[pk]-total)>Decimal('0.01')
                   for pk,total in sales.values_list('pk','total').iterator()):
                return None
            return {(sku,name):v for sku,name,v in lines.values('product__sku','product__name')
                    .annotate(v=Sum(amount)).order_by().values_list('product__sku','product__name','v')}
        if not self.now['orders']:
            return {}
        b, a = grouped(self.now), grouped(self.old)
        if b is None or a is None:
            self.notes.append('Classement des produits suspendu. Des lignes manquent ou leur somme diffère du total de la vente.')
            return dict(coherent=False)
        if not b:
            return {}
        delta = {x:b.get(x,0)-a.get(x,0) for x in sorted(set(a)|set(b))}
        low = min(delta,key=delta.get)
        drop = bool(a and delta[low]<0)
        item = low if drop else max(b,key=b.get)
        name = ' · '.join(item) if isinstance(item,tuple) else item or 'Canal non précisé'
        if drop:
            detail = f'Plus fort recul du CA enregistré pour « {name} », de {money(a[item])} à {money(b.get(item,0))}.'
            action = ('Vérifiez les quantités, les prix et la disponibilité du produit.' if key=='produits' else
                      'Comparez le nombre de transactions et le panier sur ce canal.')
        else:
            detail = f'« {name} » arrive en tête avec {money(b[item])} de CA enregistré.'
            action = 'Vérifiez la disponibilité de cette référence.' if key=='produits' else 'Suivez le poids de ce canal dans le total des ventes.'
        if key=='canaux' and getattr(self,'show_channels',False):
            if len(delta)>12:self.notes.append('Seuls les douze plus grands écarts par canal sont affichés.')
            for label in sorted(delta,key=lambda x:-abs(delta[x]))[:12]:
                self.metric(label or 'Canal non précisé',a.get(label,0) if a else None,b.get(label,0))
            if a:
                total=sum(delta.values())
                peak=min(delta,key=delta.get) if total<0 else max(delta,key=delta.get)
                n1=self.sales(self.old).filter(channel=peak).count()
                n2=self.sales(self.now).filter(channel=peak).count()
                detail=(f'« {peak} » passe de {n1} à {n2} commandes. '
                        f'Son chiffre d’affaires passe de {money(a.get(peak,0))} à {money(b.get(peak,0))}.')
                if total and delta[peak]*total>0:
                    ratio=f'{abs(delta[peak]/total)*100:.1f}'.replace('.',',')
                    variation='de la baisse' if total<0 else 'de la hausse'
                    detail+=f' Cet écart de {money(abs(delta[peak]))} représente {ratio} % {variation} nette du chiffre d’affaires.'
                action='Comparez le panier moyen et les commandes des clients récurrents de ce canal avant de modifier les tarifs.'
        if key=='produits' and drop:
            def volume(k):
                return SaleLine.objects.filter(sale__in=self.sales(k),product__company=self.company,
                       product__sku=item[0]).aggregate(q=Sum('quantity'))['q'] or 0
            before,after=volume(self.old),volume(self.now)
            if before:
                average=a[item]/before
                effect=average*(after-before)
                detail+=f' Quantités de {before} à {after}. Effet volume au prix moyen initial de {money(effect)}.'
                if after:
                    detail+=f' Effet prix au volume actuel de {money(b[item]-a[item]-effect)}.'
                if self.now['end']==self.today:
                    stock=self.company.stocks.filter(product__company=self.company,product__sku=item[0]).first()
                    if stock and stock.quantity<=0:
                        detail+=' La référence est en rupture aujourd’hui. Vérifiez les dates de rupture avant de conclure.'
        self.card(key, (75 if key=='produits' else 60) if drop else 20,detail,action)
        return dict(groupes=len(b), principal_recul=float(delta[low]) if drop else None)

    def produits(self):
        return self.split('produits')

    def canaux(self):
        return self.split('canaux')

    def stocks(self):
        if self.now['end'] != self.today:
            self.notes.append('Stock actuel exclu du diagnostic historique.')
            return {}
        rows = self.company.stocks.filter(product__company=self.company,product__active=True)
        priority = rows.filter(quantity__lte=F('min_quantity')).select_related('product').order_by('quantity','pk')
        first = priority.first()
        if first:
            self.card('stocks',85 if first.quantity<=0 else 55,
                      f'Stock de « {first.product.name} » au seuil ou en dessous ({first.quantity} en stock, seuil de {first.min_quantity}).',
                      'Vérifiez le stock physique et les délais du fournisseur avant de commander.')
        elif not rows.exists():
            self.notes.append('Inventaire absent. Aucune conclusion sur les ruptures.')
        else:
            self.notes.append('Aucun seuil atteint dans le stock suivi actuellement.')
        return dict(suivis=rows.count(),alertes=priority.count())

    def prevision(self):
        from .automatic import sales_signature
        c = self.company
        if not getattr(self,'pair','') and self.days>=30 and self.days==c.period_days and self.now['end']==self.today:
            last=c.forecasts.filter(period_days=self.days,indicator='Chiffre d’affaires').order_by('-pk').first()
            p=last.payload if last else {}
            if (p.get('ok') and p.get('tested_count') and p.get('revision')==sales_signature(c)
                    and p.get('wape') is not None and p.get('projected_total') is not None):
                bench=''
                if p.get('mae') is not None and p.get('naive_mae') is not None:
                    label='plus faible que' if p['mae']<p['naive_mae'] else 'égale à' if p['mae']==p['naive_mae'] else 'plus élevée que'
                    bench=(f" L’erreur moyenne par jour de {money(p['mae'])} est {label} celle de la répétition de la semaine précédente ({money(p['naive_mae'])}).")
                limits=p.get('caution') or 'Comparez la projection aux prochaines ventes réelles avant tout engagement.'
                if p.get('indicative') or p['tested_count']<last.horizon:
                    limits='Projection indicative. '+limits
                if p.get('mae') is not None and p.get('naive_mae') is not None and p['mae']>=p['naive_mae']:
                    limits='Le modèle ne fait pas mieux que la référence hebdomadaire sur ce test. Évitez de fonder un engagement sur ce seul montant. '+limits
                if p['wape']>=100:
                    self.card('prevision',5,f"Projection non exploitable. Erreur absolue pondérée de {str(p['wape']).replace('.',',')} % sur {p['tested_count']} jours de test.",limits)
                    return dict(test=p['tested_count'],erreur_pct=p['wape'],horizon=last.horizon)
                self.card('prevision',5,
                          f"Le CA estimé sur {last.horizon} jours à venir est de {money(p['projected_total'])}. "
                          f"L’erreur absolue pondérée atteint {str(p['wape']).replace('.',',')} % sur {p['tested_count']} jours de test."+bench,
                          limits)
                return dict(test=p['tested_count'], erreur_pct=p['wape'], horizon=last.horizon)
        self.notes.append('Aucune prévision testée et à jour pour cette période. Vérifiez la sélection et la couverture d’au moins 30 jours dans Prévisions.')
        return {}
