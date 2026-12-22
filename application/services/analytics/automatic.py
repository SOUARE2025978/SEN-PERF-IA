"""Recalcul par entreprise après écriture et à la première lecture d’un nouvel état."""
from hashlib import sha256
from django.core.cache import cache
from django.db import transaction
from django.db.models import Sum, Count, Max
from django.utils import timezone
from apps.core.models import Company
from .alerts import sync_alerts
from .recommendations import refresh_recommendations
from .kpis import compute_kpis
from services.ml.forecast import run_revenue_forecast


def refresh(company, force=False):
    today = timezone.localdate()
    key = f'auto-v4:{company.pk}:{company.period_days}'
    signature = sales_signature(company)
    state = (signature,company.updated_at,
        company.stocks.aggregate(n=Count('id'),latest=Max('updated_at'),units=Sum('quantity'),minimum=Sum('min_quantity')),
        company.expenses.aggregate(n=Count('id'),latest=Max('updated_at'),total=Sum('amount')),
        company.objectives.aggregate(n=Count('id'),latest=Max('updated_at'),actual=Sum('actual_value'),target=Sum('target_value')),
        company.products.aggregate(n=Count('id'),latest=Max('updated_at')))
    saved=cache.get(key)
    if not force and saved and saved[0]==state:
        return saved[1]
    with transaction.atomic():
        Company.objects.select_for_update().get(pk=company.pk)
        sync_alerts(company,today)
        refresh_recommendations(company,compute_kpis(company,today,company.period_days))
        history=company.forecasts.filter(period_days=company.period_days,indicator='Chiffre d’affaires').order_by('-pk')
        last=history.first()
        failure=None
        if not last or last.payload.get('revision')!=signature:
            horizon=last.horizon if last else 30
            result=run_revenue_forecast(company,horizon,company.period_days)
            if result.get('ok'):
                result['revision']=signature
                history.create(company=company,period_days=company.period_days,indicator='Chiffre d’affaires',horizon=horizon,payload=result,
                    **{k:result[k] for k in ('model_name','mae','rmse','mape','training_points')})
            else:
                failure=result
        transaction.on_commit(lambda: cache.set(key,(state,failure),300))
        transaction.on_commit(lambda: cache.set(f'senperf:alerts-sync:{company.pk}:{company.period_days}',1,60))
    return failure


def sales_signature(company):
    today=timezone.localdate()
    sales = company.sales.filter(status='completed').aggregate(n=Count('id'),latest=Max('updated_at'),
        last=Max('date'),amount=Sum('total'),cost=Sum('cost_total'))
    from services.ml.alternatives import enabled
    signature = sha256(str(("period-v7",enabled(),company.closed_weekdays,company.closed_dates,company.period_days,today,sales)).encode()).hexdigest()
    return signature
