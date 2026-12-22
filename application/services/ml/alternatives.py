"""Candidats supplémentaires. Seul un préfixe chronologique est passé à l'ajustement."""
from datetime import timedelta
from math import isfinite
import importlib.util
import logging

logger=logging.getLogger(__name__)
MODELS={'moving':'Moyenne mobile sur sept jours','boost':'XGBoost','prophet':'Prophet'}

def enabled():
    result=['moving']
    for key,package in (('boost','xgboost'),('prophet','prophet')):
        if importlib.util.find_spec(package) is not None:result.append(key)
    return tuple(result)

def predict(key,dates,history,n):
    if len(history)<7 or not n or len(history)!=len(dates):return None
    if key=='moving':
        return [sum(history[-7:])/7]*n
    if len(history)<28:return None
    try:
        if key=='boost':
            from xgboost import XGBRegressor
            def features(seq,i):
                return [seq[i-1],seq[i-2],seq[i-7],seq[i-14],sum(seq[i-7:i])/7,
                        sum(seq[i-14:i])/14,(dates[0].weekday()+i)%7]
            model=XGBRegressor(max_depth=3,n_estimators=45,learning_rate=.08,
                               objective='reg:squarederror',random_state=42,n_jobs=1)
            model.fit([features(history,i) for i in range(14,len(history))],history[14:])
            seq=list(history)
            for _ in range(n):
                v=float(model.predict([features(seq,len(seq))])[0])
                if not isfinite(v):return None
                seq.append(max(0.,v))
            return seq[-n:]
        if key=='prophet':
            import pandas as pd
            from prophet import Prophet
            train=pd.DataFrame({'ds':pd.to_datetime(dates),'y':history})
            model=Prophet(weekly_seasonality=True,daily_seasonality=False,yearly_seasonality=False,
                          uncertainty_samples=0,n_changepoints=min(8,len(history)//10))
            model.fit(train,seed=42)
            future=pd.DataFrame({'ds':pd.to_datetime([dates[-1]+timedelta(days=i+1) for i in range(n)])})
            values=list(map(float,model.predict(future)['yhat']))
            if len(values)==n and all(isfinite(v) for v in values):
                return [max(0.,v) for v in values]
    except Exception as exc:
        # Le moteur principal reste disponible si un binaire facultatif manque.
        logger.warning('Candidat %s indisponible (%s)',key,type(exc).__name__)
    return None

