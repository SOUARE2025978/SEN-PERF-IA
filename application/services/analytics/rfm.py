"""Segments relatifs au portefeuille entier de la période, même après recherche."""
from bisect import bisect_left,bisect_right
from datetime import timedelta
from django.db.models import Max,Count,Sum,Q,F,Min


def customer_segments(company,today,query='',record_id=None):
    start=today-timedelta(days=company.period_days-1)
    completed=Q(sales__company=company,sales__status='completed',sales__date__lte=today)
    scope=completed & Q(sales__date__gte=start)
    rows=list(company.customers.annotate(
        first=Min('sales__date',filter=completed),
        last_purchase=Max('sales__date',filter=scope),
        frequency=Count('sales',distinct=True,filter=scope),
        monetary=Sum('sales__total',filter=scope)
    ).order_by(F('monetary').desc(nulls_last=True),'name','pk'))
    buyers=[c for c in rows if c.frequency]
    distributions=[sorted(getattr(c,k) for c in buyers) for k in ('last_purchase','frequency','monetary')]
    def rank(i,value):
        seq=distributions[i]
        mid=(bisect_left(seq,value)+bisect_right(seq,value))/(2*len(seq))
        return min(5,1+int(mid*5))
    out=[]
    for c in rows:
        if query and not any(query.casefold() in s.casefold() for s in [c.name,c.code]):
            continue
        if record_id is not None and str(c.pk)!=str(record_id):
            continue
        recency=(today-c.last_purchase).days if c.last_purchase else None
        code='—'
        if not c.frequency:
            segment='Sans achat'
        elif len(buyers)<5:
            segment='Actif · petit effectif'
        else:
            r,f,m=[rank(i,v) for i,v in enumerate((c.last_purchase,c.frequency,c.monetary))]
            code=f'{r} · {f} · {m}'
            if r<=2 and max(m,f)>=4:
                segment='À réactiver'
            elif r>=4 and f>=4 and m>=4 and c.frequency>=2:
                segment='Champions'
            elif m>=4:
                segment='Forte valeur'
            elif f>=4 and c.frequency>=2:
                segment='Fidèles'
            elif r<=2:
                segment='À surveiller'
            elif c.first>=start:
                segment='Nouveaux / prometteurs'
            else:
                segment='Actifs'
        out.append(dict(customer=c,recency=recency,frequency=c.frequency,monetary=c.monetary or 0,
                        segment=segment,rfm=code))
    return out
