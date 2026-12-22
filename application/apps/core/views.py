from collections import Counter
from urllib.parse import urlencode
from django.core.paginator import Paginator
from django.urls import reverse
import json
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction, IntegrityError
from django.core.exceptions import ValidationError
from datetime import date, timedelta
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth import login
from django.db.models import Sum, Count, F, Q, DecimalField, ExpressionWrapper, BooleanField, Case, When
from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST
from .models import *
from django.contrib.auth.models import User
from .forms import ImportForm, ForecastForm, SimulationForm, RegisterForm, CompanyForm, StockUpdateForm
from .preferences import preferences_for, print_accent
from .utils import ANALYSIS_ROLES, company_required, get_active_membership, forbidden_response
from . import donnees
from services.analytics.kpis import compute_kpis, pilotage_days, PILOTAGE_DAYS
from services.analytics.alerts import visible_alerts
from services.analytics.scoring import score_performance
from services.analytics.rfm import customer_segments
from services.analytics.anomalies import detect_expense_anomalies
from services.analytics.recommendations import refresh_recommendations
from services.ml.forecast import run_revenue_forecast, forecast_period
from services.reporting.pdf import report_pdf, report_summary

MAX_REPORTS = 60

def landing(request):
    if request.user.is_authenticated:
        return redirect('dashboard' if get_active_membership(request) else 'company_setup')
    return redirect('login')

def register(request):
    if request.user.is_authenticated: return redirect('landing')
    form=RegisterForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        from time import time
        from .inscription import SESSION_KEY
        user = form.save(commit=False)
        request.session[SESSION_KEY] = {
            'first_name': user.first_name, 'last_name': user.last_name,
            'email': user.email, 'empreinte': user.password, 'date': time(),
        }
        return redirect('choisir_identifiant')
    return render(request,'registration/register.html',{'form':form})

@login_required
def company_setup(request):
    form=CompanyForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        try:
            with transaction.atomic():
                company = form.save()
                Membership.objects.create(user=request.user, company=company, role='admin')
                DigitalMaturityAssessment.objects.create(
                    company=company, score=0, level='À évaluer', strengths='',
                    weaknesses='Diagnostic initial à compléter.',
                    roadmap='Importer les premières données puis lancer les analyses.')
        except IntegrityError:
            from .models import normalized_name
            if not Company.objects.filter(name_key=normalized_name(form.cleaned_data['name'])).exists():
                raise
            form.add_error('name','Une entreprise porte déjà ce nom.')
            return render(request,'company_setup.html',{'form':form})
        request.session['active_company_id'] = company.pk
        messages.success(request,'Votre entreprise a été créée avec succès.',extra_tags='temporaire')
        return redirect('dashboard')
    return render(request,'company_setup.html',{'form':form})

@login_required
@company_required
def company_settings(request):
    if request.membership.role not in {'admin','director'}: return forbidden_response(request)
    form=CompanyForm(request.POST or None,instance=request.company)
    if request.method=='POST' and form.is_valid():
        form.save(); messages.success(request,'Paramètres de l’entreprise enregistrés.'); return redirect('company_settings')
    return render(request,'company_settings.html',{'form':form})

def selected_dashboard(request):
    from services.analytics.dashboard import window_data
    days = request.period_days
    data = window_data(request.company, timezone.localdate(), days)
    if getattr(request,'forecast_failure',None):
        data['forecast']=None
    if request.membership.role == 'employee':
        # Le taux de marge (dimension « Finance ») et les recommandations chiffrées sont réservés aux profils autorisés.
        data['score'] = score_performance(data['k'], hide_finance=True)
        data['recommendations'] = []
    return data


@login_required
@company_required
def dashboard(request):
    from .workspace import WRITERS
    data = selected_dashboard(request)
    ranked=data['categories']
    base=sum(r['value'] for r in ranked)
    data['category_share']=[dict(r,share=100*r['value']/base) for r in ranked] if base else []
    data.update(
        journal_existant=bool(data['k']['orders']) or request.company.sales.exists(),
        donnees_vides=not (request.company.sales.exists() or request.company.products.exists() or request.company.expenses.exists()),
        day_choices=PILOTAGE_DAYS, selected=data['k'],
        latest_sales=request.company.sales.filter(status='completed', date__range=(data['k']['start'], data['k']['end']))
            .order_by('-date','-pk').values('date','reference','total')[:4],
        forecast_window=forecast_period(data['forecast'].payload) if data['forecast'] else None,
        can_write=request.membership.role in WRITERS,
        can_import=request.membership.role != 'employee',
        chart_has_sales=any(row['orders'] for row in data['monthly']),
        open_alerts=visible_alerts(request.company, request.membership.role).filter(resolved=False).count(),
        chart_data={'monthly':data['monthly'], 'categories':data['categories'], 'score':data['score']},
    )
    return render(request,'dashboard.html',data)

@login_required
@require_POST
def switch_company(request):
    mid=request.POST.get('membership_id'); membership=get_object_or_404(Membership,id=mid,user=request.user,is_active=True); request.session['active_company_id']=membership.company_id
    return redirect('dashboard')

@login_required
@company_required
def sales(request):
    today=timezone.localdate(); days=request.period_days; start=today-timedelta(days=days-1)
    from services.analytics.dashboard import intervals
    k=compute_kpis(request.company,today,days)
    _,step,series=intervals(request.company,today,days,k)
    rows=[r for r in series if r['orders']]
    by_channel=list(Sale.objects.filter(company=request.company,date__range=(start,today),status='completed').values('channel').annotate(revenue=Sum('total')).order_by('-revenue'))
    return render(request,'sales.html',{'series':series,'step':step,'rows':rows,'by_channel':by_channel,'rows_json':json.dumps(rows,cls=DjangoJSONEncoder),'channels_json':json.dumps(by_channel,cls=DjangoJSONEncoder),'days':days,'k':k,'show_margin':request.membership.role!='employee'})

def _catalogue_filter(request):
    query = request.GET.get('q', '').strip()[:160]
    record = request.GET.get('fiche', '')
    record_id = int(record) if record.isascii() and record.isdigit() and len(record) <= 18 else None
    return query, record_id


@login_required
@company_required
def customers(request):
    if request.membership.role == 'employee': return forbidden_response(request)
    from .forms import ClientForm
    from .workspace import WRITERS
    from django.db import IntegrityError
    form = ClientForm(request.POST if request.method=='POST' else None, company=request.company)
    if request.method=='POST':
        if request.membership.role not in WRITERS:
            return forbidden_response(request)
        if form.is_valid():
            try:
                with transaction.atomic():
                    client=form.save()
            except IntegrityError:
                form.add_error('code', 'Code client déjà utilisé.')
            else:
                messages.success(request,'Client ajouté avec succès.')
                return redirect(reverse('customers')+'?fiche='+str(client.pk))
    query, record = _catalogue_filter(request)
    segments = customer_segments(request.company, timezone.localdate(), query, record)
    page = Paginator(segments, 25).get_page(request.GET.get('page'))
    return render(request, 'customers.html', {
        'client_form':form, 'can_add':request.membership.role in WRITERS, 'segments': page.object_list, 'page': page, 'q': query, 'record': record,
        'counts': dict(Counter(row['segment'] for row in segments)),
    })


@login_required
@company_required
def products(request):
    query, record = _catalogue_filter(request)
    products = request.company.products.select_related('category')
    if query:
        products = products.filter(Q(name__icontains=query) | Q(sku__icontains=query))
    if record is not None:
        products = products.filter(pk=record)
    completed = Q(sale_lines__sale__date__range=(request.period_start,request.period_end), sale_lines__sale__status='completed', sale_lines__sale__company=request.company)
    amount = ExpressionWrapper(F('sale_lines__unit_price') * F('sale_lines__quantity'),
                               output_field=DecimalField(max_digits=18, decimal_places=2))
    products = products.annotate(revenue=Sum(amount, filter=completed),
                                 qty=Sum('sale_lines__quantity', filter=completed))
    page = Paginator(products.order_by(F('revenue').desc(nulls_last=True), 'name', 'pk'), 25).get_page(request.GET.get('page'))
    return render(request, 'products.html', {'rows': page.object_list, 'page': page, 'q': query, 'record': record})


@login_required
@company_required
@require_POST
def stock_update(request):
    if request.membership.role not in {'admin', 'director', 'manager'}:
        return forbidden_response(request)
    form=StockUpdateForm(request.POST, company=request.company)
    if not form.is_valid():
        return _stock_page(request, form)
    d=form.cleaned_data
    try:
        with transaction.atomic():
            stock,_=Stock.objects.select_for_update().get_or_create(
                company=request.company, product=d['product'],
                defaults={'quantity':0,'min_quantity':request.company.stock_alert_threshold})
            old=stock.quantity
            if d['movement_type']=='in': new=old+d['quantity']
            elif d['movement_type']=='out': new=old-d['quantity']
            else: new=d['quantity']
            if new < 0:
                raise ValidationError(f'Stock insuffisant pour cette sortie. Disponible : {old}. Quantité demandée : {d["quantity"]}.')
            if new>100000000: raise ValidationError('Quantité de stock trop élevée.')
            diff=new-old
            stock.quantity=new
            if d['min_quantity'] is not None:
                stock.min_quantity=d['min_quantity']
            stock.save(update_fields=['quantity','min_quantity','updated_at'])
            if diff:
                StockMovement.objects.create(company=request.company,product=d['product'],
                    date=timezone.localdate(),movement_type=d['movement_type'],quantity=diff,
                    reason=d['reason'] or 'Mise à jour manuelle')
            from services.analytics.dashboard import clear_company_dashboard
            transaction.on_commit(lambda:clear_company_dashboard(request.company.pk))
        messages.success(request, 'Mouvement de stock enregistré.' if diff else 'Inventaire enregistré sans variation de quantité.')
    except ValidationError as exc:
        form.add_error('quantity', exc)
        return _stock_page(request, form)
    state = request.GET.get('etat')
    return redirect(reverse('stocks') + ('?' + urlencode({'etat': state}) if state in {'seuil', 'manquant'} else ''))

@login_required
@company_required
def stocks(request):
    return _stock_page(request)


def _stock_page(request, form=None):
    company = request.company
    if form is not None and form.errors:
        first_error = next((name for name in form.fields if name in form.errors), None)
        for name in form.fields:
            if name in form.errors:
                field = form[name]
                ids = [field.auto_id + '_erreur']
                if field.help_text:
                    ids.append(field.auto_id + '_helptext')
                field.field.widget.attrs['aria-describedby'] = ' '.join(ids)
        if first_error:
            form.fields[first_error].widget.attrs['autofocus'] = True
    all_rows = Stock.objects.filter(company=company,product__active=True).select_related('product','product__category')
    missing = Product.objects.filter(company=company, active=True, stocks__isnull=True)
    state = request.GET.get('etat', '')
    if state not in {'seuil', 'manquant','risque','rupture'}:
        state = ''
    low = all_rows.filter(quantity__lte=F('min_quantity'))
    if state=='rupture':
        all_rows=all_rows.filter(product__active=True,quantity__lte=0)
    totals=SaleLine.objects.filter(sale__company=company,sale__status='completed',
        sale__date__range=(request.period_start,request.period_end)).values('product_id').annotate(n=Sum('quantity'))
    sold={r['product_id']:r['n'] for r in totals}
    inventory=[]
    for item in (low if state=='seuil' else all_rows).order_by('quantity','product__name'):
        item.sold=sold.get(item.product_id,0)
        item.coverage=item.quantity*request.period_days/item.sold if item.sold else None
        item.at_risk=item.quantity<=item.min_quantity or (item.coverage is not None and item.coverage<7)
        if state!='risque' or (item.product.active and item.quantity>0 and item.at_risk):
            inventory.append(item)
    return render(request, 'stocks.html', {
        'rows':inventory,
        'stock_state': state, 'missing_rows': missing.order_by('name'), 'low': low.count(),
        'stock_form': form if form is not None else StockUpdateForm(company=company), 'stock_can_edit': request.membership.role in {'admin','director','manager'},
        'untracked': missing.count(), 'recent_movements': company.stock_movements.filter(date__range=(request.period_start,request.period_end)).select_related('product').order_by('-date','-created_at')[:10],
    })

@login_required
@company_required
def finance(request):
    if request.membership.role=='employee': return forbidden_response(request)
    today=timezone.localdate(); days=request.period_days; k=compute_kpis(request.company,today,days)
    expenses=request.company.expenses.filter(date__range=(k['start'], k['end'])).values('category').annotate(total=Sum('amount')).order_by('-total')
    expenses=list(expenses)
    from services.analytics.figures import income_lines
    return render(request,'finance.html',{'income':income_lines(k),'days':days,'k':k,'expenses':expenses,'expenses_json':json.dumps(expenses,cls=DjangoJSONEncoder)})

@login_required
@company_required
def scores(request):
    days = request.period_days
    k = compute_kpis(request.company, timezone.localdate(), days)
    score = score_performance(k, hide_finance=request.membership.role == 'employee')
    maturity=request.company.maturity_assessments.filter(level__contains='déclaratif').order_by('-created_at').first()
    return render(request,'scores.html',{'score': score, 'maturity': maturity, 'days': days, 'start': k['start'], 'end': k['end'], 'security_score': score['security']})

@login_required
@company_required
def anomalies(request):
    if request.membership.role == 'employee': return forbidden_response(request)
    if request.method == 'POST' and request.membership.role not in ANALYSIS_ROLES:
        return forbidden_response(request)
    if request.method=='POST':
        created=detect_expense_anomalies(request.company); messages.success(request,f'Analyse terminée : {len(created)} anomalie(s) détectée(s) ou mise(s) à jour.')
        return redirect('anomalies')
    return render(request,'anomalies.html',{'rows':request.company.anomalies.filter(period_days=request.period_days,resolved=False,date__range=(request.period_start,request.period_end)).order_by('-date','-created_at')})

@login_required
@company_required
def predictions(request):
    if request.method == 'POST' and request.membership.role not in ANALYSIS_ROLES:
        return forbidden_response(request)
    if request.method=='POST' and 'calendar' in request.POST:
        try:
            weekdays=sorted(set(int(x) for x in request.POST.getlist('closed')))
            dates=sorted(set(date.fromisoformat(x.strip()).isoformat() for x in request.POST.get('dates','').split(',') if x.strip()))
            if len(weekdays)>=7 or any(x not in range(7) for x in weekdays) or len(dates)>366:
                raise ValueError
        except ValueError:
            messages.error(request,'Calendrier invalide. Utilisez des dates AAAA-MM-JJ séparées par des virgules et laissez au moins un jour ouvert.')
        else:
            request.company.closed_dates=dates
            request.company.closed_weekdays=weekdays
            request.company.save(update_fields=['closed_dates','closed_weekdays','updated_at'])
        return redirect('predictions')
    history = request.company.forecasts.filter(period_days=request.period_days,indicator='Chiffre d’affaires').order_by('-created_at', '-pk')
    result = selected = None
    form = ForecastForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        horizon = form.cleaned_data['horizon']
        result = run_revenue_forecast(request.company, horizon,request.period_days)
        if result.get('ok'):
            from services.analytics.dashboard import clear_company_dashboard
            from services.analytics.automatic import sales_signature
            result['revision']=sales_signature(request.company)
            with transaction.atomic():
                selected = history.create(company=request.company,period_days=request.period_days, indicator='Chiffre d’affaires', horizon=horizon,
                    model_name=result['model_name'], mae=result['mae'], rmse=result['rmse'], mape=result['mape'],
                    training_points=result['training_points'], payload=result)
                transaction.on_commit(lambda: clear_company_dashboard(request.company.pk))
            return redirect(reverse('predictions') + '?' + urlencode({'calcul': selected.pk}))
    elif request.method == 'GET':
        if 'calcul' in request.GET:
            from django.http import Http404
            key = request.GET['calcul']
            if not key.isascii() or not key.isdigit() or len(key) > 18:
                raise Http404
            selected = get_object_or_404(history, pk=int(key))
        else:
            if request.forecast_failure:
                result=request.forecast_failure
            else:
                selected = history.first()
        if selected:
            result = selected.payload
            form = ForecastForm(initial={'horizon': selected.horizon})
    projection_rows = []
    if result and result.get('ok'):
        for day, amount in zip(result.get('future_dates', []), result.get('future_values', [])):
            try:
                projection_rows.append((date.fromisoformat(day), amount))
            except (TypeError, ValueError):
                continue
    followup=None
    if projection_rows:
        observed=dict(request.company.sales.filter(status='completed',date__in=[d for d,_ in projection_rows if d<timezone.localdate()]).values('date').annotate(v=Sum('total')).values_list('date','v'))
        tested=[(float(observed[d]),v) for d,v in projection_rows if d in observed]
        if tested:
            followup=dict(n=len(tested),actual=sum(a for a,v in tested),estimated=sum(v for a,v in tested),mae=sum(abs(a-v) for a,v in tested)/len(tested))
    return render(request, 'predictions.html', {
        'week':enumerate('Lundi Mardi Mercredi Jeudi Vendredi Samedi Dimanche'.split()),'followup':followup,
        'intervals':list(zip(projection_rows,result.get('daily_bands',[]))) if projection_rows else [],
        'projection_rows': projection_rows,
        'form': form, 'result': result, 'selected': selected, 'window': forecast_period(result),
        'history': history[:8], 'can_forecast': request.membership.role in ANALYSIS_ROLES,
    })


@login_required
@company_required
def recommendations(request):
    if request.membership.role == 'employee': return forbidden_response(request)
    if request.method == 'POST' and request.membership.role not in ANALYSIS_ROLES:
        return forbidden_response(request)
    if request.method=='POST' and request.POST.get('refresh'):
        k=compute_kpis(request.company,timezone.localdate(),request.period_days); refresh_recommendations(request.company,k); messages.success(request,'Recommandations recalculées à partir des données actuelles.'); return redirect('recommendations')
    from .plans import PlanForm,review
    company=request.company
    if request.method=='POST' and request.POST.get('close_plan'):
        if request.membership.role not in {'admin','director','manager'}:
            return forbidden_response(request)
        raw=request.POST['close_plan']
        if not raw.isascii() or not raw.isdigit() or len(raw)>18:
            return HttpResponse(status=400)
        plan=get_object_or_404(company.plans,days=request.period_days,pk=raw)
        plan.closed=True
        plan.save(update_fields=['closed','updated_at'])
        return redirect('recommendations')
    initial={}
    link=request.GET.get('plan','')
    if link.isdigit() and len(link)<19:
        rec=get_object_or_404(company.recommendations,period_days=request.period_days,pk=int(link))
        initial=dict(recommendation=rec.pk,action=rec.action[:240],owner=request.user.get_full_name() or request.user.username)
    form=PlanForm(company,request.POST if request.method=='POST' else None,initial=initial)
    if request.method=='POST':
        if request.membership.role not in {'admin','director','manager'}:
            return forbidden_response(request)
        if form.is_valid():
            form.record(request.user)
            messages.success(request,'Plan enregistré. Le suivi commence demain.')
            return redirect('recommendations')
    return render(request,'recommendations.html',dict(rows=company.recommendations.filter(period_days=request.period_days).order_by('-created_at'),plan_form=form,plans=review(company),expand=bool(link or form.errors)))

@login_required
@company_required
@require_POST
def recommendation_status(request,pk):
    if request.membership.role not in {'admin','director','manager'}:return forbidden_response(request)
    r=get_object_or_404(Recommendation,pk=pk,company=request.company,period_days=request.period_days); status=request.POST.get('status')
    if status in dict(Recommendation._meta.get_field('status').choices): r.status=status; r.save(update_fields=['status','updated_at'])
    return redirect('recommendations')

@login_required
@company_required
def simulator(request):
    if request.membership.role == 'employee': return forbidden_response(request)
    if request.method == 'POST' and request.membership.role not in ANALYSIS_ROLES:
        return forbidden_response(request)
    k=compute_kpis(request.company,timezone.localdate(),request.period_days); form=SimulationForm(request.POST or None); sim=None
    blocked=not k['orders'] or k['revenue']<=0 or bool(k['quality']['cost_checks'])
    if request.method=='POST' and not blocked and form.is_valid():
        p=form.cleaned_data['price_change']/100; v=form.cleaned_data['volume_change']/100; c=form.cleaned_data['cost_change']/100
        revenue=k['revenue']; cost=revenue-k['margin']; sim_rev=revenue*(1+p)*(1+v); sim_cost=cost*(1+c)*(1+v); sim_margin=sim_rev-sim_cost
        sim=Simulation.objects.create(company=request.company,user=request.user,price_change=p*100,volume_change=v*100,cost_change=c*100,baseline_revenue=revenue,simulated_revenue=sim_rev,baseline_margin=k['margin'],simulated_margin=sim_margin)
    return render(request,'simulator.html',{'form':form,'sim':sim,'k':k,'blocked':blocked})

@login_required
@company_required
def alerts(request):
    from services.analytics.alerts import ensure_alerts, SEVERITY_ORDER
    ensure_alerts(request.company)
    actives = sorted(visible_alerts(request.company, request.membership.role).filter(resolved=False),
                     key=lambda a: (SEVERITY_ORDER.get(a.severity, 9), -(a.detected_at or a.created_at).timestamp()))
    from services.analytics.alerts import destination
    for a in actives:
        a.url=destination(a.code)
    resolues = visible_alerts(request.company, request.membership.role).filter(resolved=True).order_by('-resolved_at')[:8]
    return render(request, 'alerts.html', {'actives': actives, 'resolues': resolues})

@login_required
@company_required
@require_POST
def resolve_alert(request,pk):
    """« Marquer comme lue » : la lecture ne résout jamais une alerte, seule la disparition du problème la résout."""
    a=get_object_or_404(visible_alerts(request.company,request.membership.role),pk=pk); a.is_read=True; a.save(update_fields=['is_read','updated_at']); return redirect('alerts')

@login_required
@company_required
def reports(request):
    if request.membership.role == 'employee':
        return forbidden_response(request)
    today = timezone.localdate()
    days = request.period_days
    start = today - timedelta(days=days-1)
    if request.method == 'POST':
        if request.company.reports.count() >= MAX_REPORTS:
            messages.error(request, f'Limite de {MAX_REPORTS} rapports atteinte. Téléchargez ceux dont vous avez besoin avant d’en créer de nouveaux.')
            return redirect(reverse('reports')+'?jours='+str(days))
        with transaction.atomic():
            metrics = compute_kpis(request.company, today, days)
            score = score_performance(metrics)
            report = Report(company=request.company, period_start=start, period_end=today,
                            title=f'Rapport de performance · {days} jours', summary=report_summary(metrics, score))
            accent = print_accent(preferences_for(request.user))
            report.pdf_archive = report_pdf(request.company, report, metrics, score, accent=accent).getvalue()
            report.save()
        messages.success(request, 'Rapport enregistré. Le PDF conserve les chiffres de ce bilan.')
        return redirect(reverse('reports')+'?jours='+str(days))
    rows = request.company.reports.annotate(
        fichier_conserve=Case(When(pdf_archive__isnull=False, then=True),
                                    default=False, output_field=BooleanField()),
    ).defer('pdf_archive').order_by('-created_at', '-pk')
    return render(request, 'reports.html', {'rows': rows, 'start': start, 'end': today,'days':days,'choices':PILOTAGE_DAYS})


@login_required
@company_required
def report_download(request, pk):
    if request.membership.role == 'employee':
        return forbidden_response(request)
    report = get_object_or_404(Report, pk=pk, company=request.company)
    if report.pdf_archive is not None:
        content = bytes(report.pdf_archive)
    else:
        days = (report.period_end - report.period_start).days + 1
        metrics = compute_kpis(request.company, report.period_end, days)
        content = report_pdf(request.company, report, metrics, None, historical=True,
                             accent=print_accent(preferences_for(request.user))).getvalue()
    response = HttpResponse(content, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="senperf_rapport_{report.pk}.pdf"'
    return response

@login_required
@company_required
def assistant(request):
    days = request.period_days
    first_question = ''
    if request.GET.get('jours') in {'7','30','90','180','365'}:
        first_question = f'Comment évolue mon chiffre d’affaires sur les {days} derniers jours ?'
    from services.analytics.assistant_engine import money
    charts={'ventes':'Pourquoi le chiffre d’affaires évolue-t-il ?',
        'canaux':'Quel canal contribue le plus à la variation du chiffre d’affaires ?',
        'resultat':'Explique la variation de mon résultat estimé et les actions prioritaires.',
        'charges':'Analyse mes dépenses et identifie les postes à contrôler.',
        'prevision':'Mes prévisions sont-elles fiables ?',
        'produits':'Quels produits génèrent le plus de marge brute ?'}
    first_question=charts.get(request.GET.get('lecture'),first_question)
    from services.analytics.local_copilot import privileged
    k=compute_kpis(request.company,request.period_end,days)
    summary=''
    if k['orders']:
        if privileged(request.membership.role) and k['quality']['cost_checks']:
            summary=f"{k['quality']['cost_checks']} vente(s) avec des coûts à vérifier avant d’estimer la marge."
        elif privileged(request.membership.role) and k['loss']:
            summary=f"Déficit estimé sur {days} jours · {money(-k['estimated_result'])}"
        elif k['revenue_change'] is not None:
            rate=f"{k['revenue_change']:+.1f}".replace('.',',')
            summary=f"CA sur {days} jours · {money(k['revenue'])} ({rate} % sur la période précédente)"
        else:
            summary=f"CA sur {days} jours · {money(k['revenue'])}"
    return render(request,'assistant.html',{'first_question':first_question,'days':days,'auto_summary':summary})

@login_required
@company_required
def preferences_page(request):
    from .preferences import THEMES, CHART_TYPES, DEFAULT
    return render(request,'preferences.html',{'themes':THEMES,'chart_choices':CHART_TYPES})

@login_required
@company_required
@require_POST
def preferences_save(request):
    from django.http import JsonResponse
    from django.core.exceptions import ValidationError
    from .models import UserPreference
    from .preferences import validate_preferences
    try:
        if request.content_type=='application/json': data=json.loads(request.body)
        else: data=json.loads(request.POST.get('configuration','{}'))
        config=validate_preferences(data)
        UserPreference.objects.update_or_create(user=request.user,defaults={'configuration':config})
        return JsonResponse({'ok':True,'configuration':config})
    except (ValueError,TypeError,ValidationError):
        return JsonResponse({'ok':False,'message':'Configuration invalide.'},status=400)

@login_required
@company_required
def preferences_transfer(request):
    from django.http import JsonResponse
    from .preferences import validate_preferences
    from django.core.exceptions import ValidationError
    from .models import UserPreference
    if request.method=='GET':
        pref=UserPreference.objects.filter(user=request.user).first()
        response=JsonResponse(validate_preferences(pref.configuration if pref else {}),json_dumps_params={'ensure_ascii':False,'indent':2})
        response['Content-Disposition']='attachment; filename="senperf_preferences.json"'
        return response
    if request.method=='POST':
        try:
            source=request.FILES['file']
            if source.size>32768:raise ValueError('Fichier trop volumineux')
            data=json.loads(source.read().decode('utf-8'))
            config=validate_preferences(data)
            UserPreference.objects.update_or_create(user=request.user,defaults={'configuration':config})
            messages.success(request,'Configuration importée avec succès.')
        except (KeyError,ValueError,UnicodeDecodeError,TypeError,ValidationError):messages.error(request,'Configuration invalide.')
        except Exception:messages.error(request,'Impossible de traiter la configuration.')
        return redirect('preferences')
    return HttpResponse(status=405)

@login_required
@company_required
def dashboard_export(request,fmt):
    from django.http import Http404
    from services.exporting.dashboard import download, MIMES
    if fmt not in MIMES:raise Http404
    if request.membership.role not in {'admin','director','manager','analyst'}:return forbidden_response(request)
    response = download(request.company, selected_dashboard(request), fmt,
                        accent=print_accent(preferences_for(request.user)))
    return response

@login_required
@company_required
def global_search(request):
    from django.http import JsonResponse
    q=(request.GET.get('q') or '').strip()[:80]
    if len(q)<2:return JsonResponse({'results':[]})
    results = []
    term = slugify(q.replace('’', ' ').replace("'", ' '))
    pages = [('Tableau de bord', 'dashboard'), ('Ventes', 'sales_ledger'), ('Clients', 'customers'),
             ('Produits', 'products'), ('Stocks', 'stocks'), ('Prévisions', 'predictions'),
             ('Préférences', 'preferences'), ('Assistant', 'assistant')]
    if request.membership.role != 'employee':
        pages.extend([('Rapports', 'reports'), ('Données financières', 'finance'), ('Données à importer', 'imports')])
    for name, url in pages:
        aliases = [slugify(name)]
        if url == 'dashboard':
            aliases.append('tableau-de-bord')
        if url == 'preferences':
            aliases.append('parametres')
        if term and any(term in alias for alias in aliases):
            results.append({'label': name, 'url': reverse(url), 'type': 'Page'})
    measures = [('Chiffre d’affaires', 'chiffre-d-affaires', ('chiffre-d-affaires', 'revenu'), 'ca'),
                ('Panier moyen', 'panier-moyen', ('panier-moyen',), ''),
                ('Clients actifs', 'clients-actifs', ('clients-actifs',), ''),
                ('Unités en stock', 'unites-en-stock', ('unites-en-stock', 'stock-disponible'), ''),
                ('Alertes ouvertes', 'alertes-ouvertes', ('alertes-ouvertes',), '')]
    for name, anchor, aliases, abbreviation in measures:
        if term and (term == abbreviation or any(term in alias for alias in aliases)):
            results.append({'label': name, 'url': reverse('dashboard') + '#' + anchor, 'type': 'Indicateur'})
    products = request.company.products.filter(Q(name__icontains=q) | Q(sku__icontains=q)).order_by('name', 'pk')
    for product in products.only('name', 'sku')[:6]:
        results.append({'label': product.name, 'reference': product.sku, 'type': 'Produit',
                        'url': reverse('products') + '?' + urlencode({'fiche': product.pk})})
    if request.membership.role != 'employee':
        clients = request.company.customers.filter(Q(name__icontains=q) | Q(code__icontains=q)).order_by('name', 'pk')
        for customer in clients.only('name', 'code')[:6]:
            results.append({'label': customer.name, 'reference': customer.code, 'type': 'Client',
                            'url': reverse('customers') + '?' + urlencode({'fiche': customer.pk})})
    for sale in request.company.sales.filter(reference__icontains=q,date__range=(request.period_start,request.period_end)).only('reference').order_by('-date', 'pk')[:4]:
        results.append({'label': sale.reference, 'type': 'Vente',
                        'url': reverse('sales_ledger') + '?' + urlencode({'q': sale.reference, 'fiche': sale.pk})})
    return JsonResponse({'results':results[:16]})

@login_required
@company_required
@require_POST
def assistant_inline(request):
    from .chat import respond
    response=respond(request)
    response['Cache-Control']='private, no-store'
    return response


@login_required
@company_required
def notifications(request):
    from django.http import JsonResponse
    from services.analytics.alerts import destination,SEVERITY_ORDER
    rows=sorted(visible_alerts(request.company, request.membership.role).filter(resolved=False),key=lambda a:SEVERITY_ORDER.get(a.severity,9))
    response=JsonResponse({'owner':f'{request.user.pk}-{request.company.pk}', 'items':[
        {'id':a.pk,'text':a.title,'url':destination(a.code),'read':a.is_read,
         'token':f'{a.pk}-{a.detected_at or a.created_at}-{a.severity}'} for a in rows]})
    response['Cache-Control']='private, no-store'
    return response
