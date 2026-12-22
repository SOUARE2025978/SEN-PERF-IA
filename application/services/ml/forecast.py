from datetime import date, timedelta
from math import sqrt
from django.db.models import Sum
from apps.core.models import Sale

def closed(company, day):
    return day.weekday() in company.closed_weekdays or day.isoformat() in company.closed_dates


def _fit_xy(xs, ys):
    n=len(xs); mx=sum(xs)/n; my=sum(ys)/n
    denom=sum((x-mx)**2 for x in xs) or 1
    slope=sum((x-mx)*(y-my) for x,y in zip(xs,ys))/denom
    return slope,my-slope*mx

def _linear_fit(values):
    return _fit_xy(list(range(len(values))),values)

def _weekday_factors(dates, values):
    mean=sum(values)/len(values) if values else 0
    if mean<=0: return [1.0]*7
    buckets=[[] for _ in range(7)]
    for d,v in zip(dates,values): buckets[d.weekday()].append(v)
    return [(sum(b)/len(b))/mean if b else 1.0 for b in buckets]

def _seasonal_model(dates, values):
    """Tendance linéaire corrigée d'un profil hebdomadaire (facteur par jour de la semaine)."""
    factors=_weekday_factors(dates,values)
    xs=[]; ys=[]
    for i,(d,v) in enumerate(zip(dates,values)):
        f=factors[d.weekday()]
        if f>0.05: xs.append(i); ys.append(v/f)
    if len(xs)<5: return None
    slope,intercept=_fit_xy(xs,ys)
    return factors,slope,intercept

def _seasonal_predict(model, index, day):
    factors,slope,intercept=model
    return max(0,(intercept+slope*index)*factors[day.weekday()])

def _seasonal_candidate(dates, values, split):
    if split<14: return None
    model=_seasonal_model(dates[:split],values[:split])
    if model is None: return None
    pred=[_seasonal_predict(model,i,dates[i]) for i in range(split,len(values))]
    return {'name':'Tendance linéaire avec profil hebdomadaire','pred':pred,'metrics':_metrics(values[split:],pred),'seasonal':True}

def _build_series(daily,company):
    """Les jours inconnus interrompent la série. Une vente enregistrée prime sur le calendrier."""
    series=[]
    filled=0
    for row in reversed(daily):
        if series:
            day=series[-1][0]-timedelta(days=1)
            while day>row['date'] and closed(company,day):
                series.append((day,0.))
                filled+=1
                day-=timedelta(days=1)
            if day>row['date']:
                break
        series.append((row['date'],float(row['v'])))
    return list(reversed(series)),filled


def _metrics(actual,pred):
    if not actual: return (0,0,0)
    errors=[abs(a-p) for a,p in zip(actual,pred)]
    mae=sum(errors)/len(errors); rmse=sqrt(sum((a-p)**2 for a,p in zip(actual,pred))/len(actual))
    valid=[abs((a-p)/a)*100 for a,p in zip(actual,pred) if a]
    mape=sum(valid)/len(valid) if valid else 0
    return round(mae,2),round(rmse,2),round(mape,2)

def _linear_candidate(values, split):
    train=values[:split]; valid=values[split:]
    slope,intercept=_linear_fit(train)
    pred=[max(0,intercept+slope*i) for i in range(split,len(values))]
    return {'name':'Régression linéaire temporelle','pred':pred,'metrics':_metrics(valid,pred)}

def _rf_candidate(values, split, lags=7):
    try:
        from sklearn.ensemble import RandomForestRegressor
    except ImportError:
        return None
    if split <= lags+8 or len(values)-split < 3: return None
    X=[]; y=[]
    for i in range(lags,split): X.append(values[i-lags:i]); y.append(values[i])
    model=RandomForestRegressor(n_estimators=120,max_depth=8,random_state=2026,n_jobs=1)
    model.fit(X,y)
    history=values[:split].copy(); pred=[]
    for _ in range(len(values)-split):
        p=max(0,float(model.predict([history[-lags:]])[0])); pred.append(p); history.append(p)
    return {'name':'Forêt aléatoire sur les sept derniers jours','pred':pred,'metrics':_metrics(values[split:],pred),'lags':lags}

def _rf_future(values,horizon,lags=7):
    from sklearn.ensemble import RandomForestRegressor
    X=[]; y=[]
    for i in range(lags,len(values)): X.append(values[i-lags:i]); y.append(values[i])
    model=RandomForestRegressor(n_estimators=120,max_depth=8,random_state=2026,n_jobs=1); model.fit(X,y)
    history=values.copy(); future=[]
    for _ in range(horizon):
        p=max(0,float(model.predict([history[-lags:]])[0])); future.append(p); history.append(p)
    return future

def run_revenue_forecast(company,horizon=30,days=None):
    from django.utils import timezone
    today = timezone.localdate()
    journal=Sale.objects.filter(company=company,status='completed',date__lte=today)
    if days is not None:
        if days<30:
            return {'ok':False,'message':f'La période de {days} jours est trop courte pour tester la prévision. Choisissez au moins 30 jours sur le tableau de bord.'}
        journal=journal.filter(date__gte=today-timedelta(days=days-1))
    daily=list(journal.values('date').annotate(v=Sum('total')).order_by('date'))
    if not daily:
        return {'ok': False, 'message': 'Aucune vente terminée n’est enregistrée : enregistrez ou importez vos ventes pour lancer une prévision.'}
    if (today - daily[-1]['date']).days > 7:
        return {'ok': False, 'message': 'Les dernières ventes datent de plus de sept jours. Actualisez le journal pour prévoir les ventes à venir.'}
    recent, closed_days = _build_series(daily,company)
    if len(recent) < 30:
        return {'ok': False, 'message': f'La série la plus récente couvre {len(recent)} jours (seules les fermetures déclarées valent zéro). Il en faut 30 pour calculer une prévision.'}
    dates = [d for d, _ in recent]
    values = [v for _, v in recent]
    test_start=len(values)-max(5,int(len(values)*0.15))
    split=int(test_start*0.8)
    selection=values[:test_start]
    if not any(v!=0 for v in values[test_start:]) or not any(selection[split:]):
        return {'ok':False,'message':'Prévision refusée : période de validation sans valeurs non nulles, erreur relative non définie.'}
    linear=_linear_candidate(selection,split); candidates=[linear]
    seasonal=_seasonal_candidate(dates[:test_start],selection,split)
    if seasonal: candidates.append(seasonal)
    if len(values)>=45:
        rf=_rf_candidate(selection,split)
        if rf: candidates.append(rf)
    # Origines glissantes sur le préfixe uniquement. Le bloc final reste intact.
    observed={r['date'] for r in daily}
    width=test_start-split
    starts=[split-i*width for i in range(3) if split-i*width>=14]
    def weekly(vals,cut):
        pred=[vals[cut-7+i%7] for i in range(len(vals)-cut)]
        return dict(name='Répétition de la dernière semaine',pred=pred,weekly=True,metrics=_metrics(vals[cut:],pred))
    candidates.append(weekly(selection,split))
    from .alternatives import enabled,MODELS,predict
    def extra(key,cut,end):
        vals=predict(key,dates[:cut],values[:cut],end-cut)
        if vals is not None:
            return dict(extra=key,name=MODELS[key],pred=vals,metrics=_metrics(values[cut:end],vals))
    unavailable=[]
    for key in enabled():
        if key!='moving' and (not starts or min(starts)<28):
            continue
        candidate=extra(key,split,len(selection))
        if candidate:
            candidates.append(candidate)
        else:
            unavailable.append(MODELS[key])
    for c in candidates:
        errors=[]
        for cut in starts:
            end=cut+width
            if cut==split:
                check=c
            elif c.get('extra'):
                check=extra(c['extra'],cut,end)
            elif c.get('weekly'):
                check=weekly(selection[:end],cut)
            elif c.get('seasonal'):
                check=_seasonal_candidate(dates[:end],selection[:end],cut)
            elif c is linear:
                check=_linear_candidate(selection[:end],cut)
            else:
                check=_rf_candidate(selection[:end],cut)
            if not check:
                errors=[]
                break
            errors.extend(abs(selection[j]-check['pred'][j-cut]) for j in range(cut,end) if dates[j] in observed)
        c['rolling_mae']=round(sum(errors)/len(errors),2) if errors else None
    eligible=[c for c in candidates if c['rolling_mae'] is not None]
    if not eligible:
        return {'ok':False,'message':'Pas assez de jours observés pour la validation.'}
    best=min(eligible,key=lambda c:(c['rolling_mae'],not c.get('weekly',False)))
    gap = (today - dates[-1]).days
    steps = gap + horizon
    if best.get('extra'):
        future=predict(best['extra'],dates,values,steps)
        if future is None:
            return {'ok':False,'message':'Le modèle choisi est indisponible. Vérifiez les dépendances et relancez le calcul.'}
    elif best.get('weekly'):
        future=[values[-7+i%7] for i in range(steps)]
    elif best.get('seasonal'):
        model = _seasonal_model(dates, values)
        future = [_seasonal_predict(model, len(values)+i, dates[-1]+timedelta(days=i+1)) for i in range(steps)]
    elif best is linear:
        slope, intercept = _linear_fit(values)
        future = [max(0, intercept + slope*i) for i in range(len(values), len(values)+steps)]
    else:
        future = _rf_future(values, steps, best['lags'])
    # Avancer le modèle jusqu’à demain sans convertir les jours manquants en ventes observées.
    projected = [round(v, 2) for v in future[gap:]]
    future_dates = [today + timedelta(days=i) for i in range(1, horizon+1)]
    projected=[0. if closed(company,d) else v for d,v in zip(future_dates,projected)]
    total = round(sum(projected), 2)
    change = None
    if gap or len(values) < horizon:
        comparison_note = f'La comparaison demande {horizon} jours consécutifs renseignés jusqu’au {today:%d/%m/%Y}.'
    elif not sum(values[-horizon:]):
        comparison_note = 'Le chiffre d’affaires de référence est nul.'
    else:
        baseline = sum(values[-horizon:])
        change = round((total - baseline) / baseline * 100, 1)
        start = today - timedelta(days=horizon-1)
        comparison_note = f'Par rapport aux ventes du {start:%d/%m/%Y} au {today:%d/%m/%Y}.'
    # Le choix du modèle est figé avant le test chronologique.
    if best.get('extra'):
        tested=extra(best['extra'],test_start,len(values))
        if tested is None:
            return {'ok':False,'message':'Test indépendant incomplet. Aucune prévision publiée.'}
    elif best.get('weekly'):
        tested=weekly(values,test_start)
    elif best is linear:
        tested=_linear_candidate(values,test_start)
    elif best.get('seasonal'):
        tested=_seasonal_candidate(dates,values,test_start)
    else:
        tested=_rf_candidate(values,test_start)
    # Ne pas noter le modèle sur une absence de saisie assimilée à zéro.
    observed={r['date'] for r in daily}
    indices=[i for i in range(test_start,len(values)) if dates[i] in observed]
    actual=[values[i] for i in indices]
    predicted=[tested['pred'][i-test_start] for i in indices]
    # La référence répète la dernière semaine connue avant le test, sans fuite.
    naive=[values[test_start-7+(i-test_start)%7] for i in indices]
    mae, rmse, mape = _metrics(actual,predicted)
    naive_mae=_metrics(actual,naive)[0]
    wape=round(100*sum(abs(a-p) for a,p in zip(actual,predicted))/sum(actual),1)
    residuals=sorted(abs(a-p) for a,p in zip(actual,predicted))
    # Bande empirique marginale, jamais additionnée en borne de CA cumulé.
    from math import ceil
    radius=residuals[ceil(.90*(len(residuals)+1))-1] if len(residuals)>=10 else None
    bands=[[max(0,round(v-radius,2)),round(v+radius,2)] if not closed(company,d) else [0,0]
           for d,v in zip(future_dates,projected)] if radius is not None else []
    caution=[]
    if unavailable:
        caution.append('Candidats indisponibles · '+', '.join(unavailable)+'.')
    if gap:
        caution.append(f'Dernière vente il y a {gap} jour(s). Les jours intermédiaires sont extrapolés.')
    if not bands:
        caution.append('Moins de 10 jours testés. Aucune fourchette empirique.')
    if best.get('weekly'):
        caution.append('La référence hebdomadaire est retenue pour sa performance en validation.')
    if len(indices)<7:
        caution.append("Le test couvre moins de sept jours observés.")
    if horizon>len(values)-test_start:
        caution.append("L’horizon demandé dépasse la durée du test.")
    if mae>=naive_mae:
        caution.append("Le modèle ne réduit pas l’erreur moyenne par rapport à la répétition de la dernière semaine.")
    if wape>=100:
        caution.insert(0,'Erreur cumulée au moins égale au chiffre d’affaires du test. Écartez cette projection pour les décisions budgétaires.')
    elif wape>=25:
        caution.append("Les erreurs cumulées atteignent au moins un quart du CA testé. Évitez tout engagement fondé sur cette seule projection.")
    return {
        'ok': True, 'model_name': best['name'],
        'rolling_windows':len(starts),'rolling_width':width,'rolling_mae':best['rolling_mae'],
        'daily_bands':bands,'indicative':len(indices)<7 or horizon>len(indices) or wape>=25 or mae>=naive_mae,
        'naive_mae':naive_mae,'tested_count':len(indices),'wape':wape,'caution':' '.join(caution),
        'models_compared': [{'name': c['name'], 'mape': c['metrics'][2],'rolling_mae':c['rolling_mae']} for c in candidates],
        'mae': mae, 'rmse': rmse, 'mape': mape, 'training_points': len(values),
        'history_dates': [d.isoformat() for d in dates[-90:]], 'history_values': values[-90:],
        'future_dates': [d.isoformat() for d in future_dates], 'future_values': projected,
        'projected_total': total, 'estimated_change': change, 'comparison_note': comparison_note,
        'test_start': dates[test_start].isoformat(), 'validation_days': len(values) - test_start, 'observed_until': dates[-1].isoformat(),
        'observed_from': dates[0].isoformat(), 'closed_days_counted_as_zero': closed_days,
        'confidence': 'faible' if wape>=25 or len(indices)<7 else ('moyen' if caution or wape>=10 else 'élevé'),
    }


def forecast_period(payload):
    """Les dates de projection sont aussi disponibles sur les anciens calculs."""
    days = (payload or {}).get('future_dates')
    if not isinstance(days, list) or not days:
        return None
    try:
        return {'start': date.fromisoformat(days[0]), 'end': date.fromisoformat(days[-1])}
    except (TypeError, ValueError):
        return None
