from datetime import timedelta
from decimal import Decimal
from django.db.models import Sum, Count, Min, Max, Q, F, Exists, OuterRef
from apps.core.models import Sale, SaleLine, Expense, Customer, Stock, Objective

PILOTAGE_DAYS = (7, 30, 90, 180, 365)


def pilotage_days(value):
    return next((days for days in PILOTAGE_DAYS if str(days) == str(value)), 30)


def pct_change(current, previous):
    if not previous: return 0.0 if not current else None
    return float((Decimal(str(current))-Decimal(str(previous)))/Decimal(str(previous))*100)

def compute_kpis(company, end_date, days=30):
    start=end_date-timedelta(days=days-1); prev_end=start-timedelta(days=1); prev_start=prev_end-timedelta(days=days-1)
    sales=Sale.objects.filter(company=company,status='completed',date__range=(start,end_date))
    prev=Sale.objects.filter(company=company,status='completed',date__range=(prev_start,prev_end))
    incomplete_lines = SaleLine.objects.filter(Q(unit_cost__lte=0) | Q(historical_verified=False),sale_id=OuterRef('pk'),unit_price__gt=0)
    measures = sales.annotate(incomplete_lines=Exists(incomplete_lines)).aggregate(
        revenue=Sum('total'), cost=Sum('cost_total'), orders=Count('pk'),
        clients=Count('customer_id', distinct=True), dates=Count('date', distinct=True),
        anonymous=Count('pk', filter=Q(customer__isnull=True)),
        cost_checks=Count('pk', filter=Q(total__gt=0) & (Q(cost_total__lte=0) | Q(incomplete_lines=True))),
        first=Min('date'), last=Max('date'))
    revenue = float(measures['revenue'] or 0)
    cost = float(measures['cost'] or 0)
    base = prev.aggregate(v=Sum('total'),dates=Count('date',distinct=True))
    prev_rev = float(base['v'] or 0)
    orders = measures['orders']
    margin = revenue - cost
    avg = revenue / orders if orders else 0
    expense_rows = Expense.objects.filter(company=company,date__range=(start,end_date)).aggregate(total=Sum('amount'), n=Count('pk'))
    expenses = float(expense_rows['total'] or 0)
    active_customers = measures['clients']
    # Nouveau client = premier achat terminé dans la période (et non date de création de la fiche, faussée par les imports).
    new_customers=Customer.objects.filter(company=company).annotate(first_purchase=Min('sales__date',filter=Q(sales__status='completed'))).filter(first_purchase__range=(start,end_date)).count()
    inventory = Stock.objects.filter(company=company,product__active=True).aggregate(
        n=Count('id'),low=Count('pk',filter=Q(quantity__lte=F('min_quantity'))))
    stock_count,low_stock=inventory['n'],inventory['low']
    objective = Objective.objects.filter(company=company,period_start__lte=end_date,period_end__gte=end_date,
                                         target_value__gt=0).order_by('-period_start','-pk').first()
    objective_perf = float(objective.actual_value/objective.target_value*100) if objective else 0
    quality = {'cost_checks':measures['cost_checks'],'sales_days':measures['dates'],
               'anonymous':measures['anonymous'],'first':measures['first'],'last':measures['last'],
               'expense_count':expense_rows['n'],'previous_revenue':prev_rev,'previous_days':base['dates']}
    change=pct_change(revenue,prev_rev) if orders and prev_rev else None
    threshold=float(company.sales_drop_threshold or 10)
    ready=bool(orders and not quality['cost_checks'] and quality['expense_count'])
    return {'result_ready':ready,'loss':ready and margin<expenses,
            'decline':change is not None and change<=-threshold,'threshold':threshold,
            'thin_margin':bool(revenue>0 and not quality['cost_checks'] and margin/revenue<0.2),
            'quality':quality,'start':start,'end':end_date,'revenue':revenue,'revenue_change':change,'margin':margin,'margin_rate':margin/revenue*100 if revenue else 0,'expenses':expenses,'estimated_result':margin-expenses,'orders':orders,'avg_basket':avg,'active_customers':active_customers,'new_customers':new_customers,'low_stock':low_stock,'stock_count':stock_count,'objective_perf':objective_perf,'has_objective':objective is not None}



def comparison(company, current):
    """Périodes contiguës de même longueur, montants enregistrés uniquement."""
    days=(current['end']-current['start']).days+1
    previous=compute_kpis(company,current['start']-timedelta(days=1),days)
    def amount(x):
        return f'{x:,.0f}'.replace(',', ' ')+' F CFA'
    def read(k,key):
        if key=='expenses':
            return k[key] if k['quality']['expense_count'] else None
        if key=='active_customers' and k['quality']['anonymous']==k['orders']:
            return None
        if key=='estimated_result' and not k['quality']['expense_count']:
            return None
        if not k['orders'] or (key in ('margin','estimated_result') and k['quality']['cost_checks']):
            return None
        return k[key]
    rows=[]
    for key,label in [('revenue','Chiffre d’affaires'),('orders','Ventes terminées'),
                      ('active_customers','Clients identifiés'),('expenses','Dépenses saisies'),
                      ('margin','Marge brute'),('estimated_result','Résultat estimé'),('avg_basket','Panier moyen')]:
        fmt=str if key in ('orders','active_customers') else amount
        a,b=read(previous,key),read(current,key)
        delta='—'
        if a is not None and b is not None:
            delta=f'{(b-a)*100/a:+.1f} %'.replace('.',',') if a>0 else fmt(b-a)+' (écart)'
        rows.append((label,fmt(a) if a is not None else '—',fmt(b) if b is not None else '—',delta))
    notes=[]
    actions=[]
    if current['orders'] and previous['orders']:
        volume=(current['orders']-previous['orders'])*previous['avg_basket']
        basket=current['orders']*(current['avg_basket']-previous['avg_basket'])
        notes.append(f"Écart de CA lié au nombre de ventes à panier constant (ancien panier) : {amount(volume)}. Effet du panier au volume actuel : {amount(basket)}.")
        if min(volume,basket)<0:
            actions.append("Examinez les canaux qui ont perdu des ventes." if volume<=basket else "Vérifiez les remises et les quantités par commande pour expliquer la baisse du panier.")
    else:
        actions.append("Une période sans vente enregistrée empêche la comparaison du CA. Vérifiez les dates et la couverture des imports.")
    if current['quality']['cost_checks']:
        actions.append(f"Complétez les coûts de {current['quality']['cost_checks']} vente(s) avant de juger la marge.")
    if current['orders'] and previous['orders'] and current['quality']['sales_days']!=previous['quality']['sales_days']:
        notes.append(f"Jours avec ventes sur {days} : {previous['quality']['sales_days']} puis {current['quality']['sales_days']}. Vérifiez la couverture des imports et les jours d’ouverture avant d’interpréter la variation.")
    anonymous=current['quality']['anonymous']
    if anonymous:
        actions.append(f"Rattachez les {anonymous} ventes sans client identifié avant d’interpréter l’évolution de la clientèle.")
    if current['quality']['expense_count']:
        def by_category(period):
            return dict(company.expenses.filter(date__range=(period['start'],period['end'])).values(
                'category').annotate(total=Sum('amount')).values_list('category','total').order_by())
        now=by_category(current)
        before=by_category(previous)
        category=max(sorted(now),key=lambda key:now[key]-before.get(key,0))
        increase=now[category]-before.get(category,0)
        if before and increase>0:
            actions.append(f"Examinez les factures du poste {category}. Il présente la plus forte hausse enregistrée, de {amount(before.get(category,0))} à {amount(now[category])} (+{amount(increase)}).")
        elif current['expenses']>0:
            top=max(now,key=now.get)
            actions.append(f"Contrôlez en priorité le poste {top} ({amount(now[top])}), soit {float(now[top])/current['expenses']:.0%} des dépenses saisies.")
    else:
        actions.append("Aucune charge enregistrée. Complétez le registre avant de conclure sur le résultat.")
    if all(read(k,'estimated_result') is not None for k in (previous,current)):
        notes.append(f"Variation du résultat estimé : {amount(current['estimated_result']-previous['estimated_result'])}. Variation de marge brute : {amount(current['margin']-previous['margin'])}. Variation des dépenses : {amount(current['expenses']-previous['expenses'])}.")
    return dict(rows=rows,notes=notes,actions=actions,previous=previous,current=current)
