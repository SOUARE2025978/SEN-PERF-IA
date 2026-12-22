def income_lines(k):
    if not k['result_ready']:
        return []
    ca=k['revenue']
    margin=k['margin']
    net=k['estimated_result']
    rows=[('Chiffre d’affaires',0,ca,'azure'),('Coût des ventes',ca,margin,'berry'),
          ('Marge brute',0,margin,'orchid'),('Dépenses',margin,net,'copper'),
          ('Résultat estimé',0,net,'jade' if net>=0 else 'berry')]
    floor=min(0,margin,net)
    span=max(1,ca-floor)
    return [dict(label=name,value=b-a,tone=tone,left=100*(min(a,b)-floor)/span,
                 width=100*abs(b-a)/span,zero=-100*floor/span) for name,a,b,tone in rows]
