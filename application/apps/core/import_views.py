"""Vues du centre d'importation : une seule page pour importer, contrôler, suivre et retrouver ses données."""
import csv
import io
import logging
from datetime import date

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import donnees, import_center as ic, importing as imp
from .models import Customer, Expense, Product, Stock
from .utils import company_required, forbidden_response

log = logging.getLogger(__name__)
ROLES = {'admin', 'director', 'manager', 'analyst'}


def _allowed(request):
    return request.membership.role in ROLES


def _money(v):
    return f'{v:,.0f}'.replace(',', '.') + ' F CFA'


def _history(company):
    rows = []
    for j in company.imports.exclude(status='running').order_by('-created_at')[:30]:
        d = j.details or {}
        rows.append({'job': j, 'label': imp.LABELS_JEUX.get(j.dataset_type, j.dataset_type), 'status': ic.STATUTS.get(j.status, j.status),
                     'count': d.get('created', 0) + d.get('updated', 0), 'rejected': d.get('rejected', 0),
                     'period': [date.fromisoformat(x).strftime('%d/%m/%Y') for x in d['periode']] if d.get('periode') else None,
                     'deleted': j.status == 'supprime'})
    return rows


@login_required
@company_required
def imports(request):
    if not _allowed(request):
        return forbidden_response(request)
    company, ctx = request.company, {}
    try:
        if request.method == 'POST':
            action = request.POST.get('action')
            if action == 'analyser':
                key = ic.store_upload(company, request.user, request.FILES.getlist('fichiers'))
                lot = ic.simulate(company, request.user, ic.build_lot(company, request.user, key))
                ctx['lot'] = lot
            elif action == 'controler':
                lot = ic.simulate(company, request.user, ic.build_lot(company, request.user, request.POST.get('lot', ''), request.POST))
                ctx['lot'] = lot
            elif action == 'confirmer':
                key = request.POST.get('lot', '')
                lot = ic.build_lot(company, request.user, key, request.POST)
                ic.start(company, request.user, lot, key)
                return redirect(reverse('imports') + '?' + 'lot=' + key)
            else:
                raise ValidationError('Action inconnue.')
        else:
            key = request.GET.get('lot', '')
            if key:
                state = ic.read_state(key, company)
                jobs = ic.batch_jobs(company, key)
                if state and state['state'] == 'running':
                    ctx['progress_key'] = key
                elif jobs:
                    for j in jobs:
                        j.label = imp.LABELS_JEUX.get(j.dataset_type, j.dataset_type)
                    ctx['bilan'] = {'summary': ic.summarize(jobs), 'jobs': jobs, 'key': key}
                    ctx['rejets_disponibles'] = any(j.details.get('rejets') for j in jobs)
                elif state:
                    ctx['progress_key'] = key
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
    except Exception:
        log.exception('Erreur du centre d’importation')
        messages.error(request, 'Le traitement a échoué. Vos données existantes n’ont pas été modifiées ; vous pouvez réessayer.')
    if 'lot' in ctx:
        units = ctx['lot']['units']
        ctx['lot']['ready_count'] = sum(1 for u in units if u['ready'] and not (u.get('result') or {}).get('failed'))
        ctx['lot']['blocked'] = sum(1 for u in units if u['include'] and not (u['ready'] and not (u.get('result') or {}).get('failed')))
    saved=donnees.resume(company)
    for item in saved:
        if item['key'] in ('sales','expenses'):
            item['period_count']=getattr(company,item['key']).filter(date__range=(request.period_start,request.period_end)).count()
    ctx.update(history=_history(company), donnees=saved, dataset_choices=[(k, imp.LABELS_JEUX[k]) for k in ic.ORDER if k != 'sale_customers'] + [('sale_customers', imp.LABELS_JEUX['sale_customers'])])
    return render(request, 'imports.html', ctx)


@login_required
@company_required
def import_progress(request, key):
    if not _allowed(request):
        return forbidden_response(request)
    state = ic.read_state(key, request.company)
    if state is None:
        return JsonResponse({'state': 'unknown'}, status=404)
    return JsonResponse({k: state[k] for k in ('state', 'percent', 'stage_label', 'rows_done', 'rows_total', 'units')})


@login_required
@company_required
def import_batch_report(request, key):
    if not _allowed(request):
        return forbidden_response(request)
    jobs = ic.batch_jobs(request.company, key)
    if not jobs:
        raise Http404
    return ic.report_response(jobs)


@login_required
@company_required
def import_batch_rejects(request, key):
    if not _allowed(request):
        return forbidden_response(request)
    response = ic.rejects_response(ic.batch_jobs(request.company, key))
    if response is None:
        raise Http404
    return response


@login_required
@company_required
def import_job_rejects(request, pk):
    if not _allowed(request):
        return forbidden_response(request)
    response = ic.rejects_response([get_object_or_404(request.company.imports, pk=pk)], f'lignes-a-corriger-{pk}.xlsx')
    if response is None:
        raise Http404
    return response


@login_required
@company_required
def import_job_report(request, pk):
    if not _allowed(request):
        return forbidden_response(request)
    return ic.report_response([get_object_or_404(request.company.imports, pk=pk)], f'rapport-import-{pk}.xlsx')


@login_required
@company_required
def import_templates(request):
    if not _allowed(request):
        return forbidden_response(request)
    return ic.templates_response()


@login_required
@company_required
def import_delete(request, pk):
    if not _allowed(request):
        return forbidden_response(request)
    job = get_object_or_404(request.company.imports, pk=pk)
    if job.status in ('supprime', 'running'):
        return redirect('imports')
    plan = ic.deletion_plan(request.company, job)
    if request.method == 'POST':
        if request.POST.get('confirmer') != '1':
            messages.error(request, 'Cochez la case de confirmation pour supprimer cet import.')
        else:
            try:
                ic.delete_import(request.company, job)
                messages.success(request, f'Import « {job.filename} » supprimé : {plan["total"]} enregistrement(s) retiré(s).')
                return redirect('imports')
            except ValidationError as exc:
                messages.error(request, ' '.join(exc.messages))
    return render(request, 'import_delete.html', {'job': job, 'plan': plan, 'label': imp.LABELS_JEUX.get(job.dataset_type, '')})


# --------------------------------------------------------------------------- consultation des données
BROWSE = {
    'products': {'label': 'Produits', 'cols': ['Référence', 'Nom', 'Catégorie', 'Prix de vente', 'Coût d’achat'], 'search': ['sku', 'name', 'category__name'],
                 'qs': lambda c: c.products.select_related('category').order_by('sku'),
                 'row': lambda o: [o.sku, o.name, o.category.name if o.category else '', _money(o.sale_price), _money(o.cost_price)],
                 'raw': lambda o: [o.sku, o.name, o.category.name if o.category else '', float(o.sale_price), float(o.cost_price)], 'editable': True},
    'customers': {'label': 'Clients', 'cols': ['Code', 'Nom', 'Ville', 'Téléphone', 'E-mail'], 'search': ['code', 'name', 'city', 'email'],
                  'qs': lambda c: c.customers.order_by('code'),
                  'row': lambda o: [o.code, o.name, o.city, o.phone, o.email], 'raw': lambda o: [o.code, o.name, o.city, o.phone, o.email], 'editable': True},
    'sales': {'label': 'Ventes', 'cols': ['Référence', 'Date', 'Client', 'Total'], 'search': ['reference', 'customer__name'], 'dates': 'date',
              'qs': lambda c: c.sales.select_related('customer').order_by('-date', '-pk'),
              'row': lambda o: [o.reference, o.date.strftime('%d/%m/%Y'), o.customer.name if o.customer else 'Vente au comptoir', _money(o.total)],
              'raw': lambda o: [o.reference, o.date.isoformat(), o.customer.name if o.customer else '', float(o.total)], 'editable': False},
    'stock': {'label': 'Stocks', 'cols': ['Référence', 'Produit', 'Quantité', 'Seuil minimum'], 'search': ['product__sku', 'product__name'],
              'qs': lambda c: c.stocks.select_related('product').order_by('product__sku'),
              'row': lambda o: [o.product.sku, o.product.name, o.quantity, o.min_quantity], 'raw': lambda o: [o.product.sku, o.product.name, o.quantity, o.min_quantity],
              'editable': True},
    'expenses': {'label': 'Dépenses', 'cols': ['Date', 'Nature', 'Libellé', 'Montant'], 'search': ['category', 'label'], 'dates': 'date',
                 'qs': lambda c: c.expenses.order_by('-date', '-pk'),
                 'row': lambda o: [o.date.strftime('%d/%m/%Y'), o.category, o.label, _money(o.amount)],
                 'raw': lambda o: [o.date.isoformat(), o.category, o.label, float(o.amount)], 'editable': True},
}


def _filtered(request, dataset):
    spec = BROWSE.get(dataset)
    if spec is None:
        raise Http404
    qs = spec['qs'](request.company)
    q = (request.GET.get('q') or '').strip()[:80]
    if q:
        cond = Q()
        for f in spec['search']:
            cond |= Q(**{f + '__icontains': q})
        qs = qs.filter(cond)
    lot = request.GET.get('lot', '')
    if lot.isdigit():
        qs = qs.filter(import_job_id=int(lot))
    if spec.get('dates'):
        if not lot and not (request.GET.get('du') or request.GET.get('au') or request.GET.get('tout')=='1'):
            qs=qs.filter(date__range=(request.period_start,request.period_end))
        for param, lookup in (('du', 'gte'), ('au', 'lte')):
            raw = request.GET.get(param, '')
            if raw:
                try:
                    qs = qs.filter(**{f"{spec['dates']}__{lookup}": imp.parse_day(raw)})
                except ValueError:
                    pass
    return spec, qs, q


@login_required
@company_required
def dataset_browse(request, dataset):
    if not _allowed(request):
        return forbidden_response(request)
    spec, qs, q = _filtered(request, dataset)
    page = Paginator(qs, 50).get_page(request.GET.get('page'))
    rows = [{'pk': o.pk, 'cells': spec['row'](o)} for o in page]
    keep = {k: v for k, v in request.GET.items() if k != 'page' and v}
    from urllib.parse import urlencode
    return render(request, 'import_donnees.html', {'dataset': dataset, 'spec': spec, 'page': page, 'rows': rows, 'q': q, 'du': request.GET.get('du', ''),
                  'au': request.GET.get('au', ''), 'lot': request.GET.get('lot', ''), 'query': urlencode(keep), 'total': page.paginator.count})


@login_required
@company_required
def dataset_export(request, dataset, fmt):
    if not _allowed(request):
        return forbidden_response(request)
    spec, qs, _ = _filtered(request, dataset)
    rows = [spec['raw'](o) for o in qs[:50000]]
    if fmt == 'csv':
        buf = io.StringIO(); w = csv.writer(buf, delimiter=';')
        w.writerow(spec['cols'])
        for r in rows:
            w.writerow([ic._safe(v) for v in r])
        resp = HttpResponse('\ufeff' + buf.getvalue(), content_type='text/csv; charset=utf-8')
        resp['Content-Disposition'] = f'attachment; filename="{dataset}.csv"'
        return resp
    if fmt == 'xlsx':
        return ic._xlsx(f'{dataset}.xlsx', [(spec['label'], spec['cols'], rows)])
    raise Http404


class _ProductForm(forms.ModelForm):
    class Meta: model = Product; fields = ('name', 'sale_price', 'cost_price')
class _CustomerForm(forms.ModelForm):
    class Meta: model = Customer; fields = ('name', 'city', 'phone', 'email')
class _ExpenseForm(forms.ModelForm):
    class Meta: model = Expense; fields = ('date', 'category', 'label', 'amount')
class _StockForm(forms.ModelForm):
    class Meta: model = Stock; fields = ('quantity', 'min_quantity')
EDIT_FORMS = {'products': _ProductForm, 'customers': _CustomerForm, 'expenses': _ExpenseForm, 'stock': _StockForm}


@login_required
@company_required
def record_edit(request, dataset, pk):
    if not _allowed(request):
        return forbidden_response(request)
    spec = BROWSE.get(dataset)
    if spec is None or dataset not in EDIT_FORMS:
        raise Http404
    obj = get_object_or_404(spec['qs'](request.company), pk=pk)
    form = EDIT_FORMS[dataset](request.POST or None, instance=obj)
    if request.method == 'POST' and form.is_valid():
        form.save()
        imp.refresh_analyses(request.company.pk, dataset)
        messages.success(request, 'Enregistrement corrigé.')
        return redirect('dataset_browse', dataset=dataset)
    return render(request, 'import_modifier.html', {'form': form, 'dataset': dataset, 'spec': spec, 'obj': obj})
