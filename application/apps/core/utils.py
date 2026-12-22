from functools import wraps
from django.contrib import messages
from django.shortcuts import redirect, render
from .models import Membership

ANALYSIS_ROLES = frozenset({'admin', 'director', 'manager', 'analyst'})

def get_active_membership(request):
    if not request.user.is_authenticated: return None
    qs=Membership.objects.filter(user=request.user,is_active=True).select_related('company')
    company_id=request.session.get('active_company_id')
    membership=qs.filter(company_id=company_id).first() if company_id else None
    if membership is None:
        membership=qs.order_by("company__is_demo", "pk").first()
        if membership: request.session['active_company_id']=membership.company_id
    if membership:
        from datetime import timedelta
        from django.utils import timezone
        from services.analytics.kpis import PILOTAGE_DAYS,pilotage_days
        # La préférence de navigation est propre à cette session et à cette entreprise.
        key=f'period:{request.user.pk}:{membership.company_id}'
        name=getattr(getattr(request,'resolver_match',None),'url_name',None)
        raw=request.GET.get('jours')
        if name in ('reports','assistant_inline') and request.method=='POST':
            raw=request.POST.get('jours') or raw
        if name in ('dashboard','reports') and raw in {str(n) for n in PILOTAGE_DAYS}:
            request.session[key]=int(raw)
        valid=raw in {str(n) for n in PILOTAGE_DAYS}
        days=pilotage_days(raw if valid else request.session.get(key))
        request.period_days=membership.company.period_days=days
        request.period_end=timezone.localdate()
        request.period_start=request.period_end-timedelta(days=days-1)
    return membership

def company_required(view_func):
    @wraps(view_func)
    def inner(request,*args,**kwargs):
        membership=get_active_membership(request)
        if membership is None:
            messages.error(request,"Aucune entreprise active n'est associée à ce compte.")
            return redirect('landing')
        request.membership=membership; request.company=membership.company
        from services.analytics.automatic import refresh
        from django.db import transaction
        name=request.resolver_match.url_name
        if name in {'dashboard','dashboard_export','alerts','notifications','recommendations','anomalies',
                    'predictions','assistant','assistant_inline','reports','diagnostic','scores','sales','simulator','maturity'}:
            request.forecast_failure=refresh(request.company)
        response=view_func(request,*args,**kwargs)
        if request.method=='POST' and response.status_code<400 and name in {
                'company_settings','sale_create','sale_cancel','stock_update','expense_create','objectives',
                'product_create','product_edit','import_delete','record_edit','supprimer_donnees','customers'}:
            transaction.on_commit(lambda: refresh(request.company,force=True),robust=True)
        return response
    return inner

def roles_required(*roles):
    def deco(view_func):
        @wraps(view_func)
        def inner(request,*args,**kwargs):
            membership=get_active_membership(request)
            if membership is None or membership.role not in roles:
                messages.error(request,"Vous n'avez pas l'autorisation requise.")
                return redirect('dashboard')
            request.membership=membership; request.company=membership.company
            return view_func(request,*args,**kwargs)
        return inner
    return deco

def forbidden_response(request, message='Votre rôle ne permet pas d’ouvrir cette page ou d’effectuer cette action.'):
    """Réponse 403 intégrée à l'interface (au lieu d'un texte brut)."""
    return render(request, '403.html', {'message': message}, status=403)
