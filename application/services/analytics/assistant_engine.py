"""Questions métier en français. Lecture seule dans l’entreprise active."""
import re
import unicodedata
from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.db.models import Count, F, Min, Max, Sum

from services.analytics.question_period import question_period


def normalize(value):
    # « ça » sans cédille deviendrait « ca » (chiffre d'affaires) et déclencherait une réponse hors sujet.
    value = re.sub(r'\bça\b', 'cela', value.casefold().replace('’', "'"))
    value = unicodedata.normalize('NFKD', value)
    return ' '.join(''.join(c for c in value if not unicodedata.combining(c)).split())


def money(value):
    return f'{value:,.0f}'.replace(',', '.') + ' F CFA'


def summary(sales):
    data = sales.aggregate(n=Count('pk'), total=Sum('total'), cost=Sum('cost_total'))
    total = data['total'] or Decimal(0)
    return data['n'], total, total - (data['cost'] or 0)


def limited_rank(q):
    # « les 30 derniers jours » désigne une période, pas un classement des 30 premiers.
    match = re.search(r'\b(?:top|mes|les|nos|vos|ses)\s+(\d{1,3})\b(?!\s+(?:derniers?\s+|prochains?\s+|premiers?\s+)?(?:jours?|semaines?|mois|ans?|annees?|trimestres?)\b)', q)
    if match:
        return min(20, max(1, int(match[1])))
    return 1 if re.search(r'\b(?:le meilleur|le plus|mon meilleur|quel (?:client|produit))\b', q) else 5


def find_product(company, term):
    term = term.strip(' ?!.,«»\'"')
    products = company.products.filter(sku__iexact=term)
    if not products.exists():
        products = company.products.filter(name__icontains=term)
    if not products.exists():
        ids = [pk for pk, name in company.products.values_list('pk', 'name') if term in normalize(name)][:6]
        products = company.products.filter(pk__in=ids)
    found = list(products.order_by('name')[:6])
    if not found:
        return None, 'Produit introuvable dans votre catalogue. Précisez son nom ou sa référence.'
    if len(found) > 1:
        return None, 'Plusieurs produits correspondent. Précisez la référence : ' + ', '.join(p.sku for p in found) + '.'
    return found[0], ''


def stock_answer(company, q):
    match = re.search(r"\b(?:stock (?:du produit |de l.article |de |du |pour )|(?:reference|sku)\s+)['\"]?(.+)", q)
    stocks = company.stocks.filter(product__company=company).select_related('product')
    if match:
        term = match[1].strip(' ?!.,\'"')
        product, message = find_product(company, term)
        if message:
            return message
        row = stocks.filter(product=product).first()
        if row is None:
            return f'{product.name} figure au catalogue, mais sa quantité en stock n’a pas été renseignée.'
        return f'{product.name} ({product.sku}) : {row.quantity} unités enregistrées, seuil de réapprovisionnement {row.min_quantity}.'
    count = stocks.count()
    if not count:
        return 'Aucun inventaire enregistré. Renseignez les quantités dans Stocks pour identifier les ruptures.'
    if re.search(r'\b(?:total|combien|disponible[s]?)\b', q) and not re.search(r'rupture|seuil|faible|reappro', q):
        quantity = stocks.aggregate(total=Sum('quantity'))['total']
        return f'{quantity} unités disponibles au total sur {count} références suivies.'
    low = stocks.filter(quantity__lte=0) if 'rupture' in q else stocks.filter(quantity__lte=F('min_quantity'))
    label = 'en rupture' if 'rupture' in q else 'au seuil ou en dessous'
    details = [f'{s.product.name} ({s.quantity} unités, seuil {s.min_quantity})' for s in low.order_by('quantity', 'product__name')[:5]]
    return f'{low.count()} référence(s) {label} sur {count} suivies.' + (' À examiner : ' + ' ; '.join(details) + '.' if details else '')


def _answer_local(company, question, today, role='analyst', default_days=30):
    q = normalize((question or '').strip()[:500]).strip(' ?!.')
    def has(pattern):
        return re.search(r'\b(?:' + pattern + r')\b', q) is not None

    def reply(answer, source, days=None, unmatched=False):
        return {'answer': answer, 'source': f'{company.name} · {source}', 'mode': 'analyse locale', 'period_days': days, 'unmatched': unmatched}

    if not q:
        return reply('Posez une question sur vos ventes, vos clients, vos stocks ou vos dépenses.', 'Aucune donnée consultée')
    financial = has('marges?|benefices?|profits?|rentabilite|depenses?|charges?|resultats?|couts?|rentables?')
    if financial and role == 'employee':
        return reply('Les informations financières détaillées sont réservées aux profils autorisés.', 'Droits du compte')
    if has('previsions?|prevoir|predire|prochain[e]?s?|demain|futur'):
        if company.period_days<30:
            return reply("L’historique sélectionné est trop court. Choisissez au moins 30 jours sur le tableau de bord pour tester une prévision.",'Historique insuffisant')
        from services.analytics.automatic import sales_signature
        last=company.forecasts.filter(period_days=company.period_days,indicator='Chiffre d’affaires').order_by('-pk').first()
        if last and last.payload.get('tested_count') and last.payload.get('revision')==sales_signature(company):
            payload=last.payload
            span=re.search(r'(\d+) (?:prochains? )?jours?',q)
            n=int(span[1]) if span else (1 if 'demain' in q else last.horizon)
            if 1<=n<=last.horizon:
                amount=sum(payload['future_values'][:n])
                return reply(f"Estimation sur les {n} prochains jours : **{money(amount)}**. "
                    f"Erreur relative moyenne sur le test historique : {last.mape:.1f} %. {payload.get('caution','')} Cette projection dépend de l’historique disponible.",
                    f"Prévision · {last.model_name} · {last.training_points} jours observés")
        return reply('Ouvrez Prévisions pour lancer une estimation à partir de votre historique de ventes. Précisez une période passée pour obtenir un montant réalisé.', 'Orientation vers Prévisions')
    try:
        start, end = question_period(q, today, default_days)
    except (ValueError, OverflowError):
        return reply('Précisez une période passée valide, par exemple « du 01/09/2026 au 30/09/2026 ».', 'Période à préciser')

    days = (end - start).days + 1
    period = f'du {start:%d/%m/%Y} au {end:%d/%m/%Y}'
    all_sales = company.sales.filter(status='completed')
    sales = all_sales.filter(date__range=(start, end))
    def period_reply(answer, source='Journal des ventes terminées'):
        return reply(answer, f'{source} · {period}', days)

    compare_details=has(r'compar\w*|evolu\w*|vari\w*|pourquoi|hausse|baisse') and has('clients?|marges?|depenses?|charges?|resultats?')
    if role!='employee' and (compare_details or has('bilan|performances?|diagnostic|leviers?|ameliorer|rentabilite')) and not has('stocks?|produits?|fiabilite|qualite|prix|clients? inactifs?'):
        from .kpis import comparison, compute_kpis
        evaluation=comparison(company,compute_kpis(company,end,days))
        prev=evaluation['previous']
        lines=[f"Constats · du {prev['start']:%d/%m/%Y} au {prev['end']:%d/%m/%Y} puis {period}"]
        lines.extend(f"{title} : {a} → {b} ({delta})" for title,a,b,delta in evaluation['rows'])
        if any('—' in row[1:] for row in evaluation['rows']):
            lines.append("— Données absentes ou coûts à vérifier.")
        lines.extend(evaluation['notes'])
        if evaluation['actions']:
            lines.extend(["Recommandations",*evaluation['actions']])
        return period_reply('\n'.join(lines),'Ventes terminées et dépenses saisies')

    if has('fiables?|fiabilite|qualite|coherence|completude') or 'donnees fiables' in q:
        from .kpis import compute_kpis
        metrics = compute_kpis(company,end,days)
        quality = metrics['quality']
        rows = [f"{metrics['orders']} vente(s) terminée(s) sur {quality['sales_days']} jour(s) avec activité.",
                f"{quality['anonymous']} vente(s) sans client identifié. Le classement des clients porte sur les ventes rattachées."]
        if role != 'employee':
            rows.append(f"{quality['cost_checks']} vente(s) à coût nul ou négatif à contrôler. "
                        f"{quality['expense_count']} dépense(s) enregistrée(s).")
        return period_reply('\n'.join(rows),'Contrôle du journal et des données saisies')
    if has('canal|canaux|boutique|whatsapp') and has('repartition|meilleur|ventes?|ca|chiffre|compare'):
        channels = sales.values('channel').annotate(amount=Sum('total'),orders=Count('pk')).order_by('-amount','channel')
        amounts = list(channels)
        total = sum(r['amount'] for r in amounts)
        if not total:
            return period_reply('Aucun chiffre d’affaires à répartir sur la période.')
        rows = [f"{r['channel'] or 'Non renseigné'} — {money(r['amount'])} ({r['amount']*100/total:.1f} %), {r['orders']} vente(s)." for r in amounts[:8]]
        return period_reply('Répartition par canal de vente\n'+'\n'.join(rows))
    if has('stocks?|ruptures?|inventaire|reapprovisionner|reapprovisionnement|reassort'):
        if end != today or has('historique|evolution|varie|variation|mois|annee|semaine|jours'):
            return reply('Le registre fournit la dernière quantité enregistrée. Pour un stock à une date passée, consultez les mouvements d’inventaire.', 'Registre des stocks · situation actuelle')
        return reply(stock_answer(company, q), f'Registre des stocks · consulté le {today:%d/%m/%Y}')
    if has('alertes?|risques?|anomalies?|surveiller|priorites?|prioritaires?|actions?|conseils?|recommandations?|ameliorer|strategie'):
        recs = company.recommendations.filter(period_days=company.period_days,status='open').order_by('-created_at')
        from services.analytics.alerts import visible_alerts
        if role=='employee': recs=recs.none()
        alerts = visible_alerts(company,role).filter(resolved=False).order_by('-created_at')
        parts = [f'{alerts.count()} alerte(s) ouverte(s), {recs.count()} recommandation(s) à traiter.']
        parts.extend(f'{a.title} — {a.action}' for a in alerts.order_by('severity')[:3])
        parts.extend(f'{title} — {action}' for title, action in recs.values_list('title', 'action')[:3])
        # « conseils », « améliorer », « stratégie » : questions ouvertes, mieux traitées par l'assistant IA.
        advice_only = not has('alertes?|risques?|anomalies?|surveiller|priorites?|prioritaires?|recommandations?|actions?')
        return reply('\n- '.join(parts), f'Alertes et recommandations ouvertes le {today:%d/%m/%Y}', unmatched=advice_only)
    expenses = company.expenses.filter(date__range=(start, end))
    asks_revenue = has("ca|chiffre|ventes?|revenus?|panier|commandes?")
    if has('depenses?|charges?') and not asks_revenue and not has('marges?|benefices?|profits?|resultats?|bilan'):
        groups = expenses.values('category').annotate(total=Sum('amount')).order_by('-total', 'category')
        total = expenses.aggregate(v=Sum('amount'))['v']
        if total is None:
            return period_reply('Aucune dépense enregistrée sur cette période. Saisissez vos dépenses dans Finances.', 'Registre des dépenses')
        if has('grosse[s]?|elevee[s]?|importante[s]?') and has('plus|principale'):
            row = expenses.order_by('-amount', 'pk').first()
            return period_reply(f'Dépense la plus élevée : {row.label} ({row.category}), {money(row.amount)} le {row.date:%d/%m/%Y}.', 'Registre des dépenses')
        details = ', '.join(f'{r["category"]} ({money(r["total"])})' for r in groups[:5])
        return period_reply(f'Dépenses enregistrées : {money(total)}. Principaux postes : {details}.', 'Registre des dépenses')

    # Isoler le nom de la référence avant les compléments de période.
    named = re.search(r"(?:ventes? (?:du produit |de l'article |de |du |d['’])|(?:du produit|de l'article|reference|sku)\s+)(.+)", q)
    if named and not re.match(r'(?:ce |cette |(?:le )?mois|jour|(?:la )?semaine|trimestre|la periode|l.annee|l.entreprise|hier|aujourd|\d|janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre)', named[1]):
        term = re.split(r"\s+(?:ce |cette |le mois|la semaine|sur |pendant |en |du \d|hier|aujourd|ces |les \d)", named[1])[0]
        product, message = find_product(company, term)
        if message:
            return period_reply(message, 'Catalogue produits')
        from apps.core.models import SaleLine
        data = SaleLine.objects.filter(sale__in=sales, product=product).aggregate(
            units=Sum('quantity'), revenue=Sum(F('quantity') * F('unit_price')),
            cost=Sum(F('quantity') * F('unit_cost')))
        if data['units'] is None:
            return period_reply(f'Aucune ligne de vente enregistrée pour {product.name} sur cette période.', 'Lignes des ventes terminées')
        answer = f'{product.name} : {data["units"]} unités vendues, soit {money(data["revenue"])}.'
        if financial and SaleLine.objects.filter(Q(unit_cost__lte=0)|Q(historical_verified=False),sale__in=sales,product=product,unit_price__gt=0).exists():
            answer += ' Coût unitaire à confirmer avant de calculer la marge.'
        elif financial:
            answer += f' Marge brute : {money(data["revenue"] - data["cost"])}.'
        return period_reply(answer, 'Lignes des ventes terminées')

    products = has('produits?|articles?') and has(r'vendu[se]*|top|meilleurs?|populaires?|classement|rapporte\w*|rentables?|chiffre|ca')
    clients = has('clients?|acheteurs?|fidelisation|fidelite')
    report = has('diagnostic|bilan|resume|synthese|performance')
    revenues = has("ca|chiffre|ventes?|vendu|revenus?|panier|commandes?|evolution")
    if not (products or clients or report or revenues or financial):
        return reply('Quel indicateur souhaitez-vous examiner ? Essayez « Mes 3 meilleurs clients ce mois-ci », « Stock de [nom du produit] » ou « Mes dépenses en octobre 2026 ».', 'Question à préciser', unmatched=True)
    count, total, margin = summary(sales)
    expense_total = Decimal(0)
    if financial or (report and role != 'employee'):
        expense_total = expenses.aggregate(v=Sum('amount'))['v'] or Decimal(0)
    compare = revenues and has(r'pourquoi|causes?|baiss\w*|diminu\w*|evolu\w*|compar\w*|vari\w*|hausse')
    if not count and not compare:
        limits = all_sales.aggregate(first=Min('date'), last=Max('date'))
        hint = (f' Votre journal couvre le {limits["first"]:%d/%m/%Y} au {limits["last"]:%d/%m/%Y}.'
                if limits['first'] else ' Enregistrez une vente ou importez vos fichiers de produits, de clients puis de ventes.')
        answer = ('Aucune ligne de vente exploitable pour ce classement.' if products else 'Aucune vente terminée sur cette période. CA enregistré : 0 F CFA.')
        if financial or (report and role != 'employee'):
            answer += f' Dépenses enregistrées : {money(expense_total)}.'
            if has('resultats?|profits?|benefices?'):
                answer += f' Résultat estimé après ces dépenses : {money(-expense_total)}.'
        return period_reply(answer + hint)
    if products:
        from apps.core.models import SaleLine
        lines = SaleLine.objects.filter(sale__in=sales, product__company=company)
        revenue_rank = has(r'chiffre|ca|rapporte\w*')
        by_margin = has('rentables?|marges?')
        metric = F('quantity')
        if by_margin:
            if lines.filter(Q(unit_cost__lte=0)|Q(historical_verified=False),unit_price__gt=0).exists():
                return period_reply('Vérifiez les coûts unitaires nuls ou négatifs avant de classer les produits par marge. Le classement par chiffre d’affaires reste disponible.',
                                    'Contrôle des lignes de vente')
            metric = F('quantity') * (F('unit_price') - F('unit_cost'))
        elif revenue_rank:
            metric = F('quantity') * F('unit_price')
        low = has('moins')
        rows = lines.values('product__name', 'product__sku').annotate(value=Sum(metric)).order_by('value' if low else '-value', 'product__sku')[:limited_rank(q)]
        details = [f'{i}. {r["product__name"]} — ' + (money(r['value']) if by_margin or revenue_rank else f'{r["value"]} unités') for i, r in enumerate(rows, 1)]
        label = 'marge brute' if by_margin else ('chiffre d’affaires' if revenue_rank else 'quantité vendue')
        return period_reply(f'Produits classés par {label} : ' + ' ; '.join(details) if details else 'Aucune ligne de vente exploitable pour classer les produits.', 'Lignes des ventes terminées')
    if clients:
        known = sales.filter(customer__company=company)
        if has(r'meilleurs?|top|achete|achetent|classement|plus|fidel\w*'):
            frequency = has('souvent|frequence|fideles?|fidelite')
            rows = known.values('customer__code', 'customer__name').annotate(n=Count('pk'), ca=Sum('total')).order_by('-n' if frequency else '-ca', 'customer__code')[:limited_rank(q)]
            details = [f'{r["customer__name"]} — {money(r["ca"])} pour {r["n"]} vente(s)' for r in rows]
            criterion = 'nombre d’achats' if frequency else 'chiffre d’affaires'
            return period_reply(f'Clients classés par {criterion} : ' + ' ; '.join(details) if details else 'Aucune vente rattachée à une fiche client sur cette période.')
        return period_reply(f'{known.values("customer_id").distinct().count()} client(s) identifié(s) ont acheté sur la période, pour {known.count()} vente(s) rattachée(s) à une fiche client.')
    costs_need_review = False
    if (financial or report) and role != 'employee':
        from .kpis import compute_kpis
        costs_need_review = bool(compute_kpis(company,end,days)['quality']['cost_checks'])
    if costs_need_review:
        return period_reply(f"Chiffre d’affaires : {money(total)}. Dépenses saisies : {money(expense_total)}. "
                            "Certaines ventes ont un coût nul ou négatif, ou non vérifié. Vérifiez leur coût dans le journal avant d’évaluer la marge et le résultat.",
                            'Journal des ventes et contrôle des coûts')
    if financial:
        parts = [f'Chiffre d’affaires : {money(total)}.'] if asks_revenue else []
        if not expenses.exists():
            parts.append(f'Marge brute enregistrée : {money(margin)}. Aucune dépense saisie. Complétez les charges avant d’estimer le résultat.')
            return period_reply(' '.join(parts),'Ventes terminées et registre des dépenses')
        parts.extend([f'Marge brute enregistrée : {money(margin)}.', f'Dépenses : {money(expense_total)}.',
                      f'Résultat estimé après ces dépenses : {money(margin - expense_total)}.'])
        return period_reply(' '.join(parts), 'Ventes terminées, coûts et dépenses enregistrés')
    if compare:
        previous_end = start - timedelta(days=1)
        previous_start = start - timedelta(days=days)
        n, previous, _ = summary(all_sales.filter(date__range=(previous_start, previous_end)))
        change = f'{(total - previous) / previous * 100:+.1f} %'.replace('.', ',') if previous and count else 'pourcentage indisponible (aucun CA de référence)'
        detail=''
        if n and count:
            volume=(count-n)*previous/n
            basket=total-previous-volume
            detail=f"\n- Effet du nombre de ventes : {money(volume)}.\n- Effet du panier moyen : {money(basket)}.\n"
        return period_reply(f'CA : {money(total)} contre {money(previous)}, soit {change}. Nombre de ventes : {count} contre {n}. Panier moyen : {money(total/count) if count else "indisponible"} contre {money(previous/n) if n else "indisponible"}. {detail}Ces écarts ne prouvent pas une cause commerciale.', f'Journal des ventes · comparaison avec le {previous_start:%d/%m/%Y} au {previous_end:%d/%m/%Y}')
    answer = f'Chiffre d’affaires : {money(total)} pour {count} vente(s) terminée(s). Panier moyen : {money(total/count)}.'
    if report and role != 'employee':
        answer += f' Marge brute : {money(margin)}. Dépenses enregistrées : {money(expense_total)}.'
    return period_reply(answer, 'Journal des ventes et registre des dépenses' if report and role != 'employee' else 'Journal des ventes terminées')


def answer_question(company, question, today, role='analyst', default_days=30, history=None,local_only=False):
    """Calcul exact quand la question est reconnue ; assistant IA pour toute autre question."""
    from services.analytics import llm
    q=normalize(question or '').strip(' ?!.')
    if re.fullmatch(r'(et )?(sur |pour )?(les )?(\d+ (derniers? )?jours?|hier|ce mois|cette annee|ce trimestre|le mois dernier)',q):
        previous=next((m.get('text') for m in reversed((history or [])[-6:]) if isinstance(m,dict) and m.get('role')=='user' and isinstance(m.get('text'),str)),None)
        if previous:
            subject=re.split(r'\b(?:sur|depuis|hier|aujourd|ce mois|cette annee|du |en 20|les \d+)\b',normalize(previous)) [0]
            question=subject[:230]+' '+q
    result = _answer_local(company, question, today, role, default_days)
    if local_only:return result
    if company.is_demo:
        result['source']='Données de démonstration · '+result['source']
    unmatched=result.pop('unmatched', False)
    if unmatched and not company.is_demo:
        from . import agent
        if agent.online(company):
            guided=agent.dispatch(company,question,today,role,default_days,history or [])
            if guided:return guided
    if unmatched and not company.is_demo and llm.configured():
        try:
            period = question_period(normalize(question or ''),today,default_days)
        except (ValueError,OverflowError):
            period = None
        text = llm.ask(company, (question or '').strip()[:500], today, role, history, period=period)
        if text:
            return {'answer': text, 'source': f'{company.name} · Assistant IA', 'mode': 'assistant IA', 'period_days': None}
    return result
