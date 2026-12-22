from secrets import token_hex
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction, IntegrityError
from django.db.models import Q, F, Sum
from django.http import HttpResponse, Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from .utils import company_required, forbidden_response
from .models import Product, Stock, StockMovement, Sale, Expense, Objective
from .forms import ProductEntryForm, SaleEntryForm, SaleItems, ExpenseEntryForm, ObjectiveEntryForm
from services.operations import record_sale, cancel_sale
from django.views.decorators.http import require_POST
from services.analytics.dashboard import clear_company_dashboard
from services.analytics.kpis import compute_kpis, comparison

WRITERS={'admin','director','manager'}

def forbidden(request):
    return request.membership.role not in WRITERS

@login_required
@company_required
def product_create(request):
    if forbidden(request):return forbidden_response(request)
    form=ProductEntryForm(request.POST or None,company=request.company)
    if request.method=='POST' and form.is_valid():
        try:
            with transaction.atomic():
                obj=form.save(commit=False);obj.company=request.company;obj.save()
                qty=form.cleaned_data['initial_stock']
                Stock.objects.create(company=request.company,product=obj,quantity=qty,min_quantity=form.cleaned_data['min_quantity'])
                if qty:StockMovement.objects.create(company=request.company,product=obj,date=timezone.localdate(),movement_type='in',quantity=qty,reason='Inventaire initial')
            clear_company_dashboard(request.company.pk)
            messages.success(request,'Produit et inventaire initial enregistrés.');return redirect('products')
        except IntegrityError:form.add_error('sku','Cette référence existe déjà. Actualisez et réessayez.')
    return render(request,'entry.html',{'form':form,'heading':'Ajouter un produit','intro':'Définissez son prix, son coût et son inventaire pour suivre sa rentabilité.','back':'products'})

@login_required
@company_required
def product_edit(request,pk):
    if forbidden(request):return forbidden_response(request)
    product=get_object_or_404(Product,pk=pk,company=request.company)
    form=ProductEntryForm(request.POST or None,instance=product,company=request.company)
    if request.method=='POST' and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
            clear_company_dashboard(request.company.pk)
            messages.success(request,'Produit mis à jour. Les ventes déjà enregistrées gardent le prix et le coût de l’époque.');return redirect('products')
        except IntegrityError:form.add_error('sku','Cette référence existe déjà. Actualisez et réessayez.')
    return render(request,'entry.html',{'form':form,'heading':'Modifier le produit','intro':'Corrigez le prix, le coût ou la catégorie. Le stock se règle depuis la page Stocks.','back':'products'})

@login_required
@company_required
@require_POST
def sale_cancel(request,pk):
    if forbidden(request):return forbidden_response(request)
    try:
        sale=cancel_sale(request.company,pk)
        messages.success(request,f'Vente {sale.reference} annulée : les articles sont remis en stock et les indicateurs recalculés.')
    except ValidationError as exc:
        messages.error(request,' '.join(exc.messages))
    return redirect('sales_ledger')

@login_required
@company_required
def sale_create(request):
    if forbidden(request):return forbidden_response(request)
    form=SaleEntryForm(request.POST or None,company=request.company,initial={'reference':'V-'+timezone.localdate().strftime('%Y%m%d')+'-'+token_hex(3).upper()})
    items=SaleItems(request.POST or None,prefix='articles',form_kwargs={'company':request.company})
    if request.method=='POST':
        valid=form.is_valid();items_valid=items.is_valid()
        if valid and items_valid:
            try:
                with transaction.atomic():
                    sale=record_sale(request.company,form.cleaned_data,[f.cleaned_data for f in items if f.cleaned_data and not f.cleaned_data.get('DELETE')])
                messages.success(request,'Vente enregistrée : le stock et les indicateurs ont été mis à jour.');return redirect('sales_ledger')
            except (ValidationError,IntegrityError) as exc:
                form.add_error(None,' '.join(exc.messages) if isinstance(exc,ValidationError) else 'Référence déjà utilisée ou opération concurrente. Réessayez.')
    products = Product.objects.filter(company=request.company, active=True)
    available = dict(Stock.objects.filter(company=request.company).values_list('product_id', 'quantity'))
    catalog = {str(pk): {'price': str(price), 'available': available.get(pk)} for pk, price in products.values_list('pk', 'sale_price')}
    return render(request,'sale_entry.html',{'form':form,'items':items,'catalog':catalog})

@login_required
@company_required
def sales_ledger(request):
    query=(request.GET.get('q') or '').strip()[:100]
    from django.db.models import Exists,OuterRef
    from .models import SaleLine
    invalid=SaleLine.objects.filter(Q(unit_cost__lte=0)|Q(historical_verified=False),sale_id=OuterRef('pk'),unit_price__gt=0)
    rows=Sale.objects.filter(company=request.company,date__range=(request.period_start,request.period_end)).annotate(incomplete=Exists(invalid)).select_related('customer').order_by('-date','-pk')
    record = request.GET.get('fiche', '')
    if record.isascii() and record.isdigit() and len(record) <= 18:
        rows = rows.filter(pk=int(record))
    if query:rows=rows.filter(Q(reference__icontains=query)|Q(customer__name__icontains=query))
    return render(request,'ledger.html',{'page':Paginator(rows,25).get_page(request.GET.get('page')),'q':query})

@login_required
@company_required
def expense_create(request):
    if forbidden(request):return forbidden_response(request)
    form=ExpenseEntryForm(request.POST or None,initial={'date':timezone.localdate()})
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            obj=form.save(commit=False);obj.company=request.company;obj.save()
        clear_company_dashboard(request.company.pk);messages.success(request,'Dépense enregistrée.');return redirect('finance')
    return render(request,'entry.html',{'form':form,'heading':'Enregistrer une dépense','intro':'Les dépenses alimentent le résultat estimé et la détection d’anomalies.','back':'finance'})

@login_required
@company_required
def objectives(request):
    if request.method=='POST' and forbidden(request):return forbidden_response(request)
    key=request.GET.get('modifier','')
    if key and not (key.isascii() and key.isdigit() and len(key)<=18): raise Http404
    instance=get_object_or_404(Objective,pk=int(key),company=request.company) if key else None
    form=ObjectiveEntryForm(request.POST or None,instance=instance)
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            obj=form.save(commit=False);obj.company=request.company;obj.save()
        clear_company_dashboard(request.company.pk);messages.success(request,'Objectif enregistré.');return redirect('objectives')
    rows=[]
    for obj in Objective.objects.filter(company=request.company,period_end__gte=request.period_start,period_start__lte=request.period_end).order_by('-period_end')[:100]:
        ratio=float(obj.actual_value/obj.target_value*100) if obj.target_value else 0
        rows.append({'obj':obj,'ratio':ratio,'bar':max(0,min(100,ratio))})
    return render(request,'objectives.html',{'form':form,'rows':rows,'can_write':not forbidden(request)})

@login_required
@company_required
def diagnostic(request):
    if request.membership.role=='employee':return forbidden_response(request)
    company=request.company;today=timezone.localdate();k=compute_kpis(company,today,request.period_days)
    low = k['low_stock']
    missing=Product.objects.filter(company=company,active=True,stocks__isnull=True).count()
    actions=[]
    if low:actions.append({'level':'critical','title':'Sécuriser les stocks','detail':f'{low} référence(s) au seuil ou en dessous. Vérifiez les quantités avant le réapprovisionnement.','url':'stocks','button':'Examiner les stocks','filter':'seuil'})
    change=k['revenue_change']
    if k['decline']:actions.append({'level':'warning','title':'Analyser la baisse des ventes','detail':f'Le chiffre d’affaires recule de {abs(change):.1f} % sur deux périodes de {request.period_days} jours. Ce constat ne prouve pas sa cause.','url':'sales','button':'Analyser les ventes'})
    if k['quality']['cost_checks']:
        actions.append({'level':'warning','title':'Vérifier les coûts de vente',
                        'detail':f"{k['quality']['cost_checks']} vente(s) à coût absent ou non vérifié. La dimension financière est suspendue dans le score.",
                        'url':'sales_ledger','button':'Voir les ventes'})
    if k['thin_margin']:
        actions.append(dict(level='warning',title='Marge brute sous 20 %',detail='Vérifiez les coûts et les prix de vente.',url='finance',button='Voir les finances'))
    if not k['orders'] and k['quality']['expense_count']:
        actions.append(dict(level='warning',title='Examiner les coûts et les ventes',detail='Dépenses présentes sans ventes enregistrées. Vérifiez les imports avant toute conclusion.',url='finance',button='Voir les finances'))
    if k['loss']:actions.append({'level':'critical','title':'Examiner les coûts et les dépenses','detail':f'La marge brute ne couvre pas les dépenses enregistrées sur les {request.period_days} derniers jours.','url':'finance','button':'Voir les finances'})
    if missing:actions.append({'level':'warning','title':'Compléter les inventaires','detail':f'{missing} produit(s) actif(s) sans stock renseigné : la disponibilité ne peut pas être confirmée.','url':'stocks','button':'Renseigner les stocks','filter':'manquant'})
    if not k['orders']:actions.append({'level':'info','title':'Vérifier le journal de la période','detail':f'Aucune vente terminée sur les {request.period_days} derniers jours. Les conclusions commerciales restent limitées.','url':'sale_create','button':'Saisir une vente'})
    if not actions:actions.append({'level':'info','title':'Maintenir le suivi','detail':'Aucun signal prioritaire déclenché par ces règles. Consultez les tendances et vos objectifs.','url':'objectives','button':'Consulter les objectifs'})
    from services.analytics.scoring import score_performance
    score=score_performance(k)
    ICONES={'stocks':'box','sales':'trend','finance':'wallet','sales_ledger':'sale','objectives':'target'}
    for a in actions: a['icon']=ICONES.get(a['url'],'alert')
    revenue=max(k['revenue'],0);cost=max(k['revenue']-k['margin'],0);expenses=max(k['expenses'],0)
    top=max(revenue,cost,expenses,1)
    bars=[{'label':'Chiffre d’affaires','value':revenue,'pct':round(revenue/top*100),'tone':'ca'},
          {'label':'Coût des produits vendus','value':cost,'pct':round(cost/top*100),'tone':'cost'},
          {'label':'Dépenses enregistrées','value':expenses,'pct':round(expenses/top*100),'tone':'dep'}]
    from services.analytics.figures import income_lines
    return render(request,'diagnostic.html',{'income':income_lines(k),'comparison':comparison(company,k),'k':k,'actions':actions,'low':low,'missing':missing,'score':score,'today':today,'bars':bars,'has_activity':bool(revenue or expenses),'history':company.imports.order_by('-created_at')[:5]})


@login_required
@company_required
def maturity(request):
    from .forms import MaturityForm, MATURITY_AXES
    from .models import DigitalMaturityAssessment
    if request.membership.role=='employee':return forbidden_response(request)
    form=MaturityForm(request.POST or None)
    if request.method=='POST':
        if forbidden(request):return forbidden_response(request)
        if form.is_valid():
            answers={key:form.cleaned_data[key] for key,_,_ in MATURITY_AXES}
            score=round(sum(answers.values())/12*100,1)
            strengths=[label for key,label,_ in MATURITY_AXES if answers[key]==2]
            weaknesses=[label for key,label,_ in MATURITY_AXES if answers[key]<2]
            level='Initial' if score<34 else ('En progression' if score<67 else 'Structuré')
            with transaction.atomic():
                DigitalMaturityAssessment.objects.create(company=request.company,score=score,level=level+' (déclaratif)',strengths=', '.join(strengths) or 'Aucun axe déclaré structuré.',weaknesses=', '.join(weaknesses) or 'Tous les axes sont déclarés structurés.',roadmap='Prioriser : '+(', '.join(weaknesses[:3]) or 'vérification régulière des pratiques')+'. Éléments déclarés : '+form.cleaned_data['evidence'])
            messages.success(request,'Évaluation déclarative enregistrée.');return redirect('maturity')
    return render(request,'maturity.html',{'form':form,'history':request.company.maturity_assessments.filter(level__contains='déclaratif').order_by('-created_at')[:6],'can_write':not forbidden(request)})
