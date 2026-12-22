from django.db import transaction
from django.db.models import F as models_F
from apps.core.models import Recommendation, Stock


def refresh_recommendations(company, kpis):
    """Recalcule les recommandations « à traiter » sans écraser le travail déjà engagé.

    Une recommandation déjà acceptée ou reportée n'est pas dupliquée ; sans vente enregistrée,
    aucune alerte de marge ou de baisse n'est inventée.
    """
    has_sales = kpis.get('revenue', 0) > 0 or kpis.get('orders', 0) > 0
    items = []
    if kpis['decline']:
        items.append(('high', 'Baisse du chiffre d’affaires', f"Le CA a diminué de {abs(kpis['revenue_change']):.1f} % sur la période comparable.", 'Analyser les catégories et les clients dont les achats ont reculé.'))
    cost_checks = kpis.get('quality',{}).get('cost_checks',0)
    if cost_checks:
        items.append(('medium','Vérifier les coûts de vente',f'{cost_checks} vente(s) avec un coût nul ou négatif, ou non vérifié.',
                      'Vérifier le coût dans les lignes de vente avant d’interpréter la marge.'))
    if kpis['thin_margin']:
        items.append(('high', 'Marge sous surveillance', f"Le taux de marge est de {kpis['margin_rate']:.1f} %.", 'Contrôler les coûts d’achat et la rentabilité des produits les plus vendus.'))
    if kpis['loss']:
        from django.db.models import Sum
        top=company.expenses.filter(date__range=(kpis['start'],kpis['end'])).values('category').annotate(total=Sum('amount')).order_by('-total','category').first()
        if top:
            items.append(('high','Résultat estimé négatif',
                f"Les charges dépassent la marge brute de {abs(kpis['estimated_result']):,.0f} F CFA sur {company.period_days} jours.".replace(',',' '),
                f"Vérifiez les justificatifs du premier poste, {top['category']} ({top['total']:,.0f} F CFA), avant de fixer un objectif de réduction.".replace(',',' ')))
    low = Stock.objects.filter(company=company,product__active=True, quantity__lte=models_F('min_quantity')).count()
    if low:
        items.append(('high', 'Risque de rupture de stock', f'{low} produit(s) sont au seuil minimum ou en dessous.', 'Prioriser le réapprovisionnement des références à forte rotation.'))
    if not items:
        if has_sales and (not kpis['result_ready'] or kpis['revenue_change'] is None):
            items.append(('medium','Compléter le diagnostic','La comparaison ou le résultat reste indisponible.','Vérifiez les deux journaux de ventes et les dépenses de la période.'))
        elif has_sales:
            items.append(('low', 'Aucun seuil franchi', 'Aucun signal prioritaire n’est actuellement déclenché.', 'Maintenir le suivi hebdomadaire des KPI et des objectifs.'))
        else:
            items.append(('low', 'Données à renseigner', 'Aucune vente n’est enregistrée sur la période : les indicateurs ne peuvent pas être interprétés.', 'Enregistrer vos ventes ou importer votre historique pour obtenir des recommandations.'))
    with transaction.atomic():
        pending=Recommendation.objects.filter(company=company,period_days=company.period_days,status='open')
        retained=[]
        in_progress = set(Recommendation.objects.filter(company=company,period_days=company.period_days, status__in=('accepted', 'postponed')).values_list('title', flat=True))
        for p, t, o, a in items:
            if t in in_progress:
                continue
            row=pending.filter(title=t).order_by('pk').first()
            if row is None:
                row=Recommendation.objects.create(company=company,period_days=company.period_days, priority=p, title=t, observation=o,
                     justification=f'Analyse des {company.period_days} derniers jours et du dernier inventaire connu.', action=a)
            elif (row.priority,row.observation,row.action)!=(p,o,a):
                row.priority,row.observation,row.action=p,o,a
                row.save(update_fields=['priority','observation','action','updated_at'])
            retained.append(row.pk)
        pending.exclude(pk__in=retained).delete()
    return company.recommendations.filter(period_days=company.period_days,status='open')
