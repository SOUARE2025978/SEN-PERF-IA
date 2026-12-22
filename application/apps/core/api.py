from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response
from .utils import ANALYSIS_ROLES, get_active_membership
from services.analytics.kpis import compute_kpis, pilotage_days
from apps.core.forms import ForecastForm
from services.ml.forecast import run_revenue_forecast

def _company(request):
    m=get_active_membership(request)
    return m.company if m else None
@api_view(['GET'])
def dashboard_api(request):
    membership = get_active_membership(request)
    if membership is None:
        return Response({'detail': 'Aucune entreprise active.'}, status=403)
    metrics = compute_kpis(membership.company, timezone.localdate(), membership.company.period_days)
    if not metrics['result_ready']:
        metrics['estimated_result']=None
    if not metrics['quality']['expense_count']:
        metrics['expenses']=None
    if metrics['quality']['cost_checks'] or not metrics['orders']:
        metrics['margin']=metrics['margin_rate']=None
    if membership.role not in ANALYSIS_ROLES:
        metrics['quality'].pop('cost_checks',None)
        metrics['quality'].pop('expense_count',None)
        for field in ('margin', 'margin_rate', 'expenses', 'estimated_result','result_ready','thin_margin','loss'):
            metrics.pop(field)
    return Response(metrics)


kpis_api = dashboard_api

@api_view(['POST'])
def prediction_api(request):
    membership = get_active_membership(request)
    if membership is None or membership.role not in ANALYSIS_ROLES:
        return Response({'detail': 'Votre profil ne permet pas de lancer une prévision.'}, status=403)
    if not hasattr(request.data, 'get'):
        return Response({'detail': 'Transmettez un horizon en jours.'}, status=400)
    form = ForecastForm({'indicator': 'revenue', 'horizon': request.data.get('horizon', 30)})
    if not form.is_valid():
        return Response({'detail': 'Choisissez un horizon de 7, 14, 30, 60 ou 90 jours.'}, status=400)
    result = run_revenue_forecast(membership.company, form.cleaned_data['horizon'],membership.company.period_days)
    return Response(result,status=200 if result.get('ok') else 422)
@api_view(['GET'])
def alerts_api(request):
    company=_company(request)
    if company is None: return Response({'detail':'Aucune entreprise active.'},status=403)
    from services.analytics.automatic import refresh
    refresh(company)
    from services.analytics.alerts import destination,visible_alerts
    return Response([{'url':destination(a.code),'id':a.id,'title':a.title,'severity':a.severity,'problem':a.problem,'resolved':a.resolved} for a in visible_alerts(company,get_active_membership(request).role).filter(resolved=False).order_by('-created_at')[:50]])
@api_view(['GET'])
def recommendations_api(request):
    membership=get_active_membership(request)
    if membership is None: return Response({'detail':'Aucune entreprise active.'},status=403)
    if membership.role not in ANALYSIS_ROLES: return Response({'detail':'Votre profil ne permet pas de consulter les recommandations.'},status=403)
    company=membership.company
    from services.analytics.automatic import refresh
    refresh(company)
    return Response([{'id':r.id,'title':r.title,'priority':r.priority,'action':r.action,'status':r.status} for r in company.recommendations.filter(period_days=company.period_days).order_by('-created_at')[:50]])
