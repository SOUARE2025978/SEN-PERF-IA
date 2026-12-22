"""Agrégations du tableau de bord. Périmètre entreprise explicite."""
from datetime import date, timedelta
from decimal import Decimal
from django.db.models import Sum, Count, F
from django.core.cache import cache
from django.db.models.functions import TruncMonth
from apps.core.models import Sale, SaleLine, Stock, Alert, Recommendation, PerformanceScore, Forecast
from services.analytics.kpis import compute_kpis, pct_change
from services.analytics.scoring import score_performance

def add_months(d, months):
    year = d.year + (d.month - 1 + months) // 12
    month = (d.month - 1 + months) % 12 + 1
    return date(year, month, 1)

def clear_company_dashboard(company_id, date_value=None):
    """Invalidation des trois périodes de la date active après une mutation métier."""
    from django.utils import timezone
    stamp=(date_value or timezone.localdate()).isoformat()
    cache.delete_many([f'senperf:dashboard:{company_id}:{stamp}:{period}' for period in (3,6,12)])
    cache.delete(f'senperf:alerts-sync:{company_id}')  # les alertes sont recalculées à la prochaine consultation

def dashboard_data(company, end_date, period=6):
    period = period if period in (3, 6, 12) else 6
    key=f'senperf:dashboard:{company.pk}:{end_date.isoformat()}:{period}'
    cached=cache.get(key)
    if cached is not None:return cached
    k = compute_kpis(company, end_date)
    first = add_months(end_date.replace(day=1), 1-period)
    from_date = add_months(first, -1)
    rows = list(Sale.objects.filter(company=company, status='completed', date__gte=from_date, date__lte=end_date)
                .annotate(month=TruncMonth('date')).values('month').annotate(total=Sum('total'), orders=Count('id')).order_by('month'))
    values = {(r['month'].year, r['month'].month): r for r in rows}
    monthly = []
    for i in range(period):
        month=add_months(first,i)
        r=values.get((month.year,month.month),{})
        monthly.append({'month':month.strftime('%m/%Y'), 'label':month.strftime('%m/%Y'), 'revenue':float(r.get('total') or 0),'orders':r.get('orders') or 0,'partial':(month.year,month.month)==(end_date.year,end_date.month)})
    latest = monthly[-1]['revenue']; previous_month=values.get((add_months(end_date.replace(day=1),-1).year,add_months(end_date.replace(day=1),-1).month),{}).get('total') or 0
    category_rows=list(SaleLine.objects.filter(sale__company=company, sale__status='completed', product__company=company, sale__date__gte=first, sale__date__lte=end_date)
        .values('product__category__name').annotate(total=Sum(F('quantity')*F('unit_price'))).order_by('-total', 'product__category__name'))
    categories=[{'name':r['product__category__name'] or 'Sans catégorie','value':float(r['total'] or 0)} for r in category_rows[:8]]
    if len(category_rows) > 8:
        rest = category_rows[8:]
        categories.append({'name': f'Autres catégories ({len(rest)})',
                           'value': float(sum(r['total'] or 0 for r in rest))})
    stock_total=Stock.objects.filter(company=company,product__active=True).aggregate(total=Sum('quantity'))['total'] or 0
    prev_stock=None # Absence de cliché historique ; variation impossible à déterminer honnêtement.
    active_alerts=list(Alert.objects.filter(company=company,resolved=False).order_by('-created_at')[:3])
    recommendations=list(Recommendation.objects.filter(company=company,status='open').order_by('-created_at')[:3])
    # Aucun score sauvegardé périmé : calcul de lecture uniquement.
    score = score_performance(k)
    latest_forecast=Forecast.objects.filter(company=company,indicator='Chiffre d’affaires').order_by('-created_at').first()
    result={'k':k,'score':score,'period':period,'monthly':monthly,'categories':categories,'stock_total':stock_total,'stock_change':prev_stock,'alerts':active_alerts,'recommendations':recommendations,'forecast':latest_forecast,
            'month_revenue':latest,'month_change':pct_change(latest,previous_month),'notifications_count':0,'products_untracked':company.products.filter(active=True,stocks__isnull=True).count(),'sales_period_note':'Indicateurs des 30 derniers jours (les graphiques affichent la période sélectionnée).'}
    cache.set(key,result,30)
    return result


def window_data(company, end, days):
    """Deux fenêtres contiguës, regroupées sur les mêmes intervalles."""
    k = compute_kpis(company, end, days)
    sales,step,rows=intervals(company,end,days,k)
    categories = SaleLine.objects.filter(sale__in=sales.filter(date__gte=k['start']), product__company=company).values(
        'product__category__name').annotate(amount=Sum(F('quantity')*F('unit_price'))).order_by('-amount')
    ranked=[{'name':r['product__category__name'] or 'Sans catégorie','value':float(r['amount'])} for r in categories]
    if len(ranked)>8:
        ranked[8:]=[{'name':f'Autres catégories ({len(ranked)-8})','value':sum(r['value'] for r in ranked[8:])}]
    return dict(k=k, days=days, monthly=rows, step=step, peak=max(rows,key=lambda r:r['revenue']),
                daily_average=k['revenue']/days, previous=sum(r['prior'] for r in rows),
                categories=ranked,
                stock_total=Stock.objects.filter(company=company,product__active=True).aggregate(n=Sum('quantity'))['n'] or 0,
                products_untracked=company.products.filter(active=True,stocks__isnull=True).count(),
                alerts=list(company.alerts.filter(period_days=days,resolved=False).order_by('severity')),
                recommendations=list(company.recommendations.filter(period_days=days,status='open')[:5]),
                score=score_performance(k), forecast=company.forecasts.filter(period_days=days,indicator='Chiffre d’affaires').order_by('-pk').first())


def intervals(company,end,days,k):
    start = k['start']
    sales = company.sales.filter(status='completed', date__range=(start-timedelta(days=days), end))
    daily = {r['date']: r for r in sales.values('date').annotate(amount=Sum('total'), n=Count('id')).order_by()}
    step = 1 if days <= 30 else (7 if days <= 180 else 14)
    rows = []
    for offset in range(0, days, step):
        first = start + timedelta(days=offset)
        last = min(first+timedelta(days=step-1), end)
        dates = [first+timedelta(days=j) for j in range((last-first).days+1)]
        def label(shift):
            a,b = first-timedelta(days=shift),last-timedelta(days=shift)
            return f'{a:%d/%m/%Y}' if a==b else f'{a:%d/%m/%Y} – {b:%d/%m/%Y}'
        rows.append(dict(span=len(dates),prior_count=sum(daily.get(d-timedelta(days=days),{}).get('n',0) for d in dates),month=label(0), label=first.strftime('%d/%m'), prior_label=label(days),
                         orders=sum(daily.get(d,{}).get('n',0) for d in dates),
                         revenue=float(sum(daily.get(d,{}).get('amount',0) for d in dates)),
                         prior=float(sum(daily.get(d-timedelta(days=days),{}).get('amount',0) for d in dates))))
    return sales,step,rows
