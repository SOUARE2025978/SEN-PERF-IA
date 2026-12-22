"""Barème de pilotage interne, version 2. Aucun rang sectoriel."""
WEIGHTS={'finance':40,'commercial':30,'stocks':20,'operations':10}

def clamp(v):
    return max(0.,min(100.,float(v)))


def score_performance(k,hide_finance=False):
    dims=dict.fromkeys((*WEIGHTS,'clients','digital','security'),0.)
    evaluated=[]
    rules=[]
    def add(key,title,value,rule):
        evaluated.append(key)
        dims[key]=round(clamp(value),2)
        rules.append(dict(name=title,value=dims[key],rule=rule))
    if k['result_ready'] and not hide_finance and k['revenue']>0:
        rate=k['estimated_result']/k['revenue']*100
        add('finance','Rentabilité',50+2*rate,'50 à l’équilibre, puis 2 points par point de résultat estimé rapporté au CA. Les dépenses saisies sont déduites.')
    if k['revenue_change'] is not None:
        add('commercial','Commercial',50+k['revenue_change'],'50 à CA stable, puis 1 point par point de variation du CA.')
    if k['stock_count']:
        add('stocks','Stocks',100*(1-k['low_stock']/k['stock_count']),'Part des références suivies au-dessus du seuil, inventaire actuel.')
    if k.get('has_objective'):
        add('operations','Objectifs',k['objective_perf'],'Réalisation déclarée divisée par la cible du dernier objectif actif.')
    coverage=sum(WEIGHTS[x] for x in evaluated)
    valid=coverage>=70 and {'finance','commercial'}.issubset(evaluated)
    reason='Les deux périodes doivent contenir des ventes comparables, avec coûts et dépenses renseignés sur la période étudiée.'
    if hide_finance:
        reason='Le score consolidé nécessite un accès aux données financières.'
    value=sum(dims[x]*WEIGHTS[x] for x in evaluated)/coverage if valid else 0.
    if valid and k['loss']:
        value=min(value,49.)
        reason='Plafond de 49 points appliqué en raison du déficit estimé.'
    elif valid:
        reason='Évaluation des opérations enregistrées. Vérifiez la couverture des deux périodes.'
    return dict(dims,global_score=round(value,1),available=valid,coverage=coverage,
                evaluated=evaluated,rules=rules,partial=coverage<100,reason=reason)
