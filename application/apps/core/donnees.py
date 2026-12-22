"""Suppression, par type, des données importées d'une entreprise."""
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Category, Customer, Expense, Product, Purchase, Sale, SaleLine, Stock, StockMovement
from .utils import company_required, forbidden_response

ROLES_AUTORISES = {'admin', 'director', 'manager', 'analyst'}

# (clé, libellé, nom au pluriel pour les messages, conséquence affichée avant confirmation)
TYPES = [
    ('sales', 'Ventes', 'vente', 'Les ventes et leurs lignes sont effacées. Le stock n’est pas modifié.'),
    ('expenses', 'Dépenses', 'dépense', 'Les dépenses enregistrées sont effacées.'),
    ('stock', 'État des stocks', 'ligne de stock', 'Les quantités en stock et leur historique de mouvements sont effacés.'),
    ('customers', 'Clients', 'client', 'Les clients sont effacés. Leurs ventes sont conservées comme ventes au comptoir.'),
    ('products', 'Produits', 'produit', 'Les produits, leurs stocks et les catégories sont effacés. Supprimez d’abord les ventes.'),
]
LIBELLES = {key: label for key, label, _, _ in TYPES}


def _compter(company, key):
    if key == 'sales': return Sale.objects.filter(company=company).count()
    if key == 'expenses': return Expense.objects.filter(company=company).count()
    if key == 'stock': return Stock.objects.filter(company=company).count()
    if key == 'customers': return Customer.objects.filter(company=company).count()
    if key == 'products': return Product.objects.filter(company=company).count()
    return 0


def resume(company):
    """Une entrée par type de données, avec le nombre d'éléments enregistrés."""
    lignes = []
    for key, label, unite, consequence in TYPES:
        n = _compter(company, key)
        lignes.append({'key': key, 'label': label, 'count': n, 'unite': unite, 'consequence': consequence})
    return lignes


def supprimer(company, key, refresh=True):
    """Efface un type de données. Retourne le nombre d'éléments supprimés, ou lève ValueError."""
    with transaction.atomic():
        if key == 'sales':
            n = Sale.objects.filter(company=company).count()
            Sale.objects.filter(company=company).delete()
        elif key == 'expenses':
            n = Expense.objects.filter(company=company).count()
            Expense.objects.filter(company=company).delete()
        elif key == 'stock':
            n = Stock.objects.filter(company=company).count()
            Stock.objects.filter(company=company).delete()
            StockMovement.objects.filter(company=company).delete()
        elif key == 'customers':
            n = Customer.objects.filter(company=company).count()
            Customer.objects.filter(company=company).delete()
        elif key == 'products':
            if SaleLine.objects.filter(sale__company=company).exists():
                raise ValueError('Des ventes utilisent encore ces produits. Supprimez d’abord les ventes.')
            n = Product.objects.filter(company=company).count()
            Purchase.objects.filter(company=company).delete()
            Product.objects.filter(company=company).delete()
            Category.objects.filter(company=company).delete()
        else:
            raise ValueError('Type de données inconnu.')
    if refresh:
        _actualiser(company, key)
    return n


def _actualiser(company, key):
    """Recalcule les analyses qui dépendent des données retirées."""
    from services.analytics.dashboard import clear_company_dashboard
    from services.analytics.kpis import compute_kpis
    from services.analytics.recommendations import refresh_recommendations
    try:
        clear_company_dashboard(company.pk)
        refresh_recommendations(company, compute_kpis(company, timezone.localdate(),company.period_days))
        clear_company_dashboard(company.pk)
    except Exception:
        logging.getLogger(__name__).exception('Actualisation des analyses après suppression impossible')


@login_required
@company_required
@require_POST
def supprimer_donnees(request, key):
    if request.membership.role not in ROLES_AUTORISES:
        return forbidden_response(request)
    if key not in LIBELLES:
        messages.error(request, 'Type de données inconnu.')
        return redirect('imports')
    if request.POST.get('confirmer') != '1':
        messages.error(request, 'Cochez la case de confirmation pour supprimer ces données.')
        return redirect('imports')
    try:
        n = supprimer(request.company, key)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect('imports')
    if n:
        messages.success(request, f'{LIBELLES[key]} : {n} élément{"s" if n > 1 else ""} supprimé{"s" if n > 1 else ""}.')
    else:
        messages.info(request, f'{LIBELLES[key]} : il n’y avait rien à supprimer.')
    return redirect('imports')
