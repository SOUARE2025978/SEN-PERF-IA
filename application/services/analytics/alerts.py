"""Alertes intelligentes : chaque alerte correspond à une situation réellement détectée dans les données.

- Une alerte par situation (clé `code`) : pas de doublon, l'alerte existante est mise à jour.
- Quand la situation disparaît, l'alerte est résolue automatiquement ; si elle revient, elle est réactivée.
- Consulter une alerte (is_read) ne la résout jamais : seule la disparition du problème la résout.
"""
import logging
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from apps.core.models import Alert, Sale, SaleLine, Stock
from services.analytics.kpis import compute_kpis
from services.analytics.scoring import score_performance

CACHE_SECONDS = 60
SEVERITY_ORDER = {'critical': 0, 'warning': 1, 'info': 2}


def _noms(items, limite=5):
    items = list(items)
    texte = ', '.join(items[:limite])
    return texte + (f' et {len(items) - limite} autre(s)' if len(items) > limite else '')


def detect(company, today):
    """Retourne la liste des situations anormales détectées aujourd'hui (liste de dictionnaires)."""
    found = []
    if not Sale.objects.filter(company=company, status='completed').exists() and not Stock.objects.filter(company=company).exists() and not company.expenses.exists() and not company.objectives.exists():
        company.anomalies.filter(period_days=company.period_days,metric='Dépenses quotidiennes',resolved=False).update(resolved=True)
        return found
    days=company.period_days
    k = compute_kpis(company, today, days)

    stocks = list(Stock.objects.filter(company=company, product__active=True).select_related('product'))
    ruptures = [s for s in stocks if s.quantity <= 0]
    if ruptures:
        found.append({
            'code': 'stock_rupture', 'severity': 'critical',
            'title': f'{len(ruptures)} produit(s) en rupture de stock',
            'problem': f'Stock épuisé : {_noms(s.product.name for s in ruptures)}.',
            'indicators': f'{len(ruptures)} référence(s) à 0 unité sur {len(stocks)} suivie(s).',
            'risk': 'Ventes perdues tant que le produit n’est pas réapprovisionné.',
            'explanation': 'La quantité en stock est nulle ou négative.',
            'action': 'Passez commande en priorité pour ces produits ou retirez-les de l’offre.'})
    seuil = [s for s in stocks if 0 < s.quantity <= s.min_quantity]
    ventes = {r['product_id']: r['q'] for r in SaleLine.objects.filter(
        sale__company=company, sale__status='completed', sale__date__gt=today - timedelta(days=days), sale__date__lte=today)
        .values('product_id').annotate(q=Sum('quantity'))}
    couverture = []
    for s in stocks:
        vendu = ventes.get(s.product_id, 0)
        if s.quantity > 0 and vendu:
            jours = s.quantity / (vendu / days)
            if jours < 7 and s not in seuil:
                couverture.append((s, jours))
    a_risque = {s.product_id: s for s in seuil}
    for s, _ in couverture:
        a_risque.setdefault(s.product_id, s)
    if a_risque:
        pire = min((s.quantity / (ventes[s.product_id] / days) for s in a_risque.values() if ventes.get(s.product_id)), default=None)
        found.append({
            'code': 'stock_risque', 'severity': 'critical' if pire is not None and pire < 3 else 'warning',
            'title': f'Risque de rupture : {len(a_risque)} produit(s)',
            'problem': f'Stock sous le seuil d’alerte ou inférieur à 7 jours de ventes : {_noms(s.product.name for s in a_risque.values())}.',
            'indicators': f'{len(a_risque)} référence(s)' + (f' ; couverture minimale estimée : {pire:.1f} jour(s).' if pire is not None else '.'),
            'risk': 'Rupture probable avant le prochain réapprovisionnement.',
            'explanation': f'Comparaison du stock actuel au seuil minimum et au rythme de vente des {days} derniers jours.',
            'action': 'Planifiez le réapprovisionnement de ces références cette semaine.'})

    seuil_baisse=k['threshold']
    if k['loss']:
        found.append(dict(code='resultat_negatif',severity='critical',title='Résultat estimé négatif',
            problem='Les dépenses saisies dépassent la marge brute.',
            indicators=f"Déficit estimé de {abs(k['estimated_result']):,.0f} F CFA sur {days} jours.".replace(',',' '),
            risk='La rentabilité est fragilisée.',explanation='Marge brute moins dépenses saisies.',
            action='Vérifiez les charges les plus importantes et les coûts de vente.'))
    if k['decline']:
        found.append({
            'code': 'ca_baisse', 'severity': 'critical' if k['revenue_change'] <= -2 * seuil_baisse else 'warning',
            'title': f'Baisse du chiffre d’affaires de {abs(k["revenue_change"]):.1f} %',
            'problem': f'Le chiffre d’affaires des {days} derniers jours recule par rapport aux {days} jours précédents.',
            'indicators': f'Variation : {k["revenue_change"]:.1f} % (seuil d’alerte : -{seuil_baisse:.0f} %).',
            'risk': 'Dégradation de la trésorerie si la tendance se poursuit.',
            'explanation': f'Comparaison de deux périodes consécutives de {days} jours, ventes terminées uniquement.',
            'action': 'Identifiez les produits et clients en recul dans « Analyse des ventes ».'})

    from apps.core.models import Anomaly
    from services.analytics.anomalies import detect_expense_anomalies
    detect_expense_anomalies(company,today)
    anomalies = list(Anomaly.objects.filter(company=company, period_days=days,date__range=(k['start'],today),resolved=False).order_by('-date')[:20])
    if anomalies:
        graves = [a for a in anomalies if a.severity == 'critical']
        found.append({
            'code': 'anomalies', 'severity': 'critical' if graves else 'warning',
            'title': f'{len(anomalies)} anomalie(s) détectée(s)',
            'problem': 'Des valeurs s’écartent nettement du comportement habituel : ' + _noms((f'{a.metric} du {a.date:%d/%m/%Y}' for a in anomalies), 3) + '.',
            'indicators': f'{len(anomalies)} anomalie(s) non résolue(s), dont {len(graves)} critique(s).',
            'risk': 'Erreur de saisie, fraude ou événement exceptionnel non identifié.',
            'explanation': 'Détection statistique (score Z) sur l’historique de l’entreprise.',
            'action': 'Ouvrez « Détection d’anomalies » et vérifiez les justificatifs.'})

    score = score_performance(k)
    if k['thin_margin']:
        found.append({
            'code': 'perf_marge', 'severity': 'warning', 'title': f'Marge brute faible : {k["margin_rate"]:.1f} %',
            'problem': f'La marge brute des {days} derniers jours est inférieure à 20 % du chiffre d’affaires.',
            'indicators': f'Marge brute : {k["margin_rate"]:.1f} % du CA.',
            'risk': 'Les charges fixes risquent de ne pas être couvertes.',
            'explanation': 'Seuil de vigilance interne de l’application, pas une norme sectorielle.',
            'action': 'Révisez les prix de vente ou renégociez les coûts d’achat des produits les moins rentables.'})
    if k.get('has_objective') and k['objective_perf'] < 50:
        found.append({
            'code': 'perf_objectifs', 'severity': 'warning', 'title': f'Objectif atteint à {k["objective_perf"]:.0f} %',
            'problem': 'La réalisation déclarée reste très inférieure à la cible fixée.',
            'indicators': f'Réalisation : {k["objective_perf"]:.0f} % de la cible.',
            'risk': 'Objectif de la période compromis.', 'explanation': 'Réalisation déclarée divisée par la cible.',
            'action': 'Réajustez le plan d’action ou la cible dans « Objectifs ».'})

    change=k['revenue_change']
    if change is not None and abs(change)>=50 and k['quality']['previous_days']>=days/2 and k['orders']:
        found.append({'code':'variation_inhabituelle','severity':'warning' if change<0 else 'info',
            'title':f"Variation marquée du rythme de vente ({change:+.0f} %)",
            'problem':f"Le CA moyen par jour a varié de {change:+.1f} % par rapport aux {days} jours précédents.",
            'indicators':f"{k['quality']['previous_days']} puis {k['quality']['sales_days']} jours avec ventes sur {days}.",
            'risk':'Une variation importante peut modifier les besoins de stock.',
            'explanation':'Comparaison sur deux périodes consécutives de même durée.',
            'action':'Vérifiez le calendrier des ouvertures, les dates des imports et les promotions.'})
    # Les tendances internes portent sur trois tranches de même longueur.
    span=days//3
    if span>=7:
        totals=[0.0]*3
        rows=company.sales.filter(status='completed',date__range=(today-timedelta(days=3*span-1),today))
        for row in rows.values('date').annotate(total=Sum('total')).order_by():
            totals[(today-row['date']).days//span]+=float(row['total'])
        recent,middle,old=totals
        if old>middle>recent>0 and (1-recent/old)*100>=seuil_baisse:
            found.append({'code':'prevision_baisse','severity':'warning',
                'title':f'Ventes en recul sur trois tranches de {span} jours',
                'problem':f'Le CA baisse à chaque tranche de {span} jours dans la période analysée.',
                'indicators':f'{old:,.0f} → {middle:,.0f} → {recent:,.0f} F CFA.'.replace(',', '.'),
                'risk':'Un recul prolongé peut fragiliser la marge.',
                'explanation':'Trois tranches complètes comptées depuis la fin de période. Cette tendance décrit les ventes enregistrées.',
                'action':'Comparez le nombre de ventes et le panier moyen dans le diagnostic.'})
    return found


def sync_alerts(company, today=None):
    """Aligne les alertes enregistrées sur les situations détectées. Idempotent."""
    today = today or timezone.localdate()
    detected = {d['code']: d for d in detect(company, today)}
    now = timezone.now()
    with transaction.atomic():
        for code, d in detected.items():
            rows = list(company.alerts.filter(period_days=company.period_days,code=code).order_by('-id'))
            fields = {k: d[k] for k in ('title', 'severity', 'problem', 'indicators', 'risk', 'explanation', 'action')}
            if rows:
                obj, doublons = rows[0], rows[1:]
                for extra in doublons:
                    extra.delete()
                reactivee = obj.resolved
                aggrave = SEVERITY_ORDER[d['severity']] < SEVERITY_ORDER.get(obj.severity, 9)
                for k_, v in fields.items():
                    setattr(obj, k_, v)
                if reactivee:
                    obj.resolved, obj.resolved_at, obj.is_read, obj.detected_at = False, None, False, now
                elif aggrave:
                    obj.is_read = False
                obj.save()
            else:
                Alert.objects.create(company=company,period_days=company.period_days, code=code, source='SEN-PERF', detected_at=now, **fields)
        # Tout ce qui n'est plus détecté (y compris d'anciennes alertes sans code) est résolu automatiquement.
        company.alerts.filter(period_days=company.period_days,resolved=False).exclude(code__in=list(detected)).update(resolved=True, resolved_at=now, is_read=True)
    return len(detected)


def ensure_alerts(company, force=False):
    """Synchronise au plus une fois par minute, et immédiatement après toute modification de données."""
    key = f'senperf:alerts-sync:{company.pk}:{company.period_days}'
    if not force and cache.get(key):
        return
    try:
        sync_alerts(company)
        cache.set(key, 1, CACHE_SECONDS)
    except Exception:
        logging.getLogger(__name__).exception('Synchronisation des alertes impossible')


def destination(code):
    from django.urls import reverse
    route,query={
        'stock_rupture':('stocks','?etat=rupture#inventaire'),
        'stock_risque':('stocks','?etat=risque#inventaire'),
        'ca_baisse':('dashboard','#evolution'),
        'variation_inhabituelle':('dashboard','#evolution'),
        'anomalies':('anomalies',''),
        'resultat_negatif':('finance',''),
        'perf_marge':('finance','#marge'),
        'perf_objectifs':('objectives',''),
        'prevision_baisse':('diagnostic',''),
    }.get(code,('diagnostic',''))
    return reverse(route)+query


def visible_alerts(company,role):
    alerts=company.alerts.filter(period_days=company.period_days)
    if role=='employee':
        alerts=alerts.exclude(code__in=['perf_marge','anomalies','resultat_negatif'])
    return alerts
