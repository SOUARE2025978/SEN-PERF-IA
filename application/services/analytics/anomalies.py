from math import sqrt
from django.db.models import Sum
from apps.core.models import Expense, Anomaly

MIN_POINTS = 8


def detect_expense_anomalies(company,today=None):
    """Jours de dépenses anormalement ÉLEVÉES (score Z).

    - Seules les dépenses trop fortes sont signalées : un jour calme n'est pas une anomalie.
    - Avec n points, le score Z maximal possible est (n-1)/√n ; le niveau « critique » est donc relatif
      à ce plafond tant que l'historique est court (sinon il serait inatteignable avant 11 jours).
    - Les anomalies signalées lors d'une analyse précédente et qui ne le sont plus sont marquées résolues.
    """
    from datetime import timedelta
    from django.utils import timezone
    today=today or timezone.localdate()
    start=today-timedelta(days=company.period_days-1)
    rows = list(Expense.objects.filter(company=company,date__range=(start,today)).values('date').annotate(v=Sum('amount')).order_by('date'))
    if len(rows) < MIN_POINTS:
        Anomaly.objects.filter(company=company,period_days=company.period_days, metric='Dépenses quotidiennes', resolved=False).update(resolved=True)
        return []
    vals = [float(r['v']) for r in rows]
    n = len(vals)
    mean = sum(vals) / n
    std = sqrt(sum((v - mean) ** 2 for v in vals) / n) or 1
    z_cap = (n - 1) / sqrt(n)
    critical_at = min(3.0, 0.85 * z_cap)
    created, flagged = [], set()
    for r, v in zip(rows, vals):
        z = (v - mean) / std
        if z >= 2:
            sev = 'critical' if z >= critical_at else 'warning'
            obj, _ = Anomaly.objects.update_or_create(
                company=company, period_days=company.period_days,date=r['date'], metric='Dépenses quotidiennes',
                defaults={'value': v, 'expected_value': mean, 'severity': sev, 'resolved': False,
                          'explanation': f'Dépenses du jour nettement supérieures à la moyenne (écart statistique z={z:.1f}).',
                          'recommended_action': 'Vérifier les justificatifs et la catégorie de dépense avant validation.'})
            created.append(obj)
            flagged.add(r['date'])
    # Anciennes alertes automatiques devenues sans objet (données corrigées, moyenne qui évolue…).
    Anomaly.objects.filter(company=company,period_days=company.period_days, metric='Dépenses quotidiennes', resolved=False).exclude(date__in=flagged).update(resolved=True)
    return created
