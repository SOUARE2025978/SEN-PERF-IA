"""Dossier de gestion commun à l’archive et au tableau de bord."""
from io import BytesIO
from xml.sax.saxutils import escape
from datetime import timedelta
from django.db.models import Sum, Count, F
from django.utils import timezone
from reportlab.lib.colors import HexColor
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Flowable
from reportlab.lib.pagesizes import A4
from apps.core.templatetags.senperf_format import fcfa, fmtint, pct
from apps.core.models import SaleLine
from services.analytics.kpis import compute_kpis


def dossier(company,data,accent,title):
    k=data['k']
    start,end=k['start'],k['end']
    days=(end-start).days+1
    prev=compute_kpis(company,start-timedelta(days=1),days)
    sales=company.sales.filter(date__range=(start,end),status='completed')
    lines=SaleLine.objects.filter(sale__in=sales,product__company=company)
    out=BytesIO()
    doc=SimpleDocTemplate(out,pagesize=A4,leftMargin=42,rightMargin=42,topMargin=72,bottomMargin=54,
                          title=title+' | '+company.name,author='SEN-PERF AI')
    story=[]
    color=HexColor(accent)
    ink='#132F36'
    def p(text,size=10,bold=False,tone=ink,align=0):
        return Paragraph(escape(str(text)),ParagraphStyle('p',fontName='Helvetica-Bold' if bold else 'Helvetica',
            fontSize=size,leading=size*1.32,textColor=HexColor(tone),alignment=align))
    def heading(label):
        story.extend([Spacer(1,15),p(label,13,True,accent),Spacer(1,7)])
    def table(headers,rows,widths):
        cells=[[p(v,9,True,'#FFFFFF',2 if j else 0) for j,v in enumerate(headers)]]
        cells.extend([[p(v,9,j==1,ink,2 if j else 0) for j,v in enumerate(row)] for row in rows])
        t=Table(cells,colWidths=widths,repeatRows=1,hAlign='LEFT')
        t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),color),('ROWBACKGROUNDS',(0,1),(-1,-1),[HexColor('#EFF5F4'),HexColor('#FFFFFF')]),
            ('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5),('VALIGN',(0,0),(-1,-1),'MIDDLE')]))
        story.append(t)
    def page(c,doc):
        c.setFillColor(color);c.rect(0,794,596,48,stroke=0,fill=1)
        c.setFillColorRGB(1,1,1);c.setFont('Helvetica-Bold',12);c.drawString(42,813,'SEN-PERF AI')
        c.setFont('Helvetica',10);c.drawRightString(553,813,f'{title}   /   {days} jours')
        c.setFillColor(HexColor(ink));c.setFont('Helvetica',8)
        label='Données fictives' if company.is_demo else 'Document interne'
        c.drawString(42,28,f'{start:%d/%m/%Y} - {end:%d/%m/%Y}     |     {label}     |     Montants en F CFA')
        c.drawRightString(553,28,f'Page  {doc.page}')
    story.extend([p(company.name,20,True),p(f'{company.sector or "Activité non renseignée"}   /   {company.location}   /   Du {start:%d/%m/%Y} au {end:%d/%m/%Y}',10)])
    heading('01    Résultats et évolution')
    delta=k['revenue']-prev['revenue']
    change=pct(k['revenue_change']) if k['revenue_change'] is not None else 'comparaison indisponible'
    result_note = (f"Coûts à vérifier sur {k['quality']['cost_checks']} vente(s). Le résultat reste à évaluer."
                   if k['quality']['cost_checks'] else f"Résultat estimé après coûts et dépenses saisis : {fcfa(k['estimated_result'])}.")
    if not k['result_ready']:
        result_note='Résultat indisponible. Vérifiez les ventes, les coûts et les dépenses.'
    summary=(f"Le chiffre d’affaires atteint {fcfa(k['revenue'])}, soit un écart de {fcfa(delta)} ({change})."
             if k['revenue_change'] is not None else "Variation du CA indisponible. Vérifiez les deux périodes de ventes.")
    story.append(p(summary+' '+result_note))
    story.extend([Spacer(1,10),p(f"Comparaison avec la période du {prev['start']:%d/%m/%Y} au {prev['end']:%d/%m/%Y}.",9),Spacer(1,6)])
    metrics=[('Chiffre d’affaires','revenue'),('Coût des ventes','cost'),('Marge brute','margin'),('Dépenses','expenses'),
             ('Résultat estimé','estimated_result'),('Ventes terminées','orders'),('Panier moyen','avg_basket'),
             ('Clients actifs','active_customers'),('Nouveaux acheteurs','new_customers')]
    rows=[]
    for label,key in metrics:
        a,b=[x[key] if key!='cost' else x['revenue']-x['margin'] for x in (k,prev)]
        requires_cost = key in {'cost','margin','estimated_result'}
        def known(period):
            if key=='expenses':
                return bool(period['quality']['expense_count'])
            if key=='estimated_result':
                return period['result_ready']
            return bool(period['orders'] and not (requires_cost and period['quality']['cost_checks']))
        current_ok,previous_ok=known(k),known(prev)
        rows.append([label, fmtint(round(a)) if current_ok else 'À vérifier',
                     fmtint(round(b)) if previous_ok else 'À vérifier',
                     (('+' if a>b else '')+fmtint(round(a-b))) if current_ok and previous_ok else '—'])
    table(['Indicateur','Période étudiée','Précédente','Écart'],rows,[158,116,116,108])
    heading('Trajectoire du chiffre d’affaires')
    class Chart(Flowable):
        width=498
        height=132
        def wrap(self,availableWidth,availableHeight):
            return 498,132
        def draw(self):
            c=self.canv
            rows=data['monthly']
            high=max(1,max(max(r['revenue'],r['prior']) for r in rows))
            dx=490/len(rows)
            c.setFont('Helvetica',8)
            for i,r in enumerate(rows):
                for j,key in enumerate(('prior','revenue')):
                    c.setFillColor(color if j else HexColor('#BACACF'))
                    c.rect(i*dx+j*dx*.4,18,dx*.38,88*r[key]/high,stroke=0,fill=1)
                if i in {round(j*(len(rows)-1)/5) for j in range(6)}:
                    c.setFillColor(HexColor(ink));c.drawString(min(i*dx,470),5,r['label'])
            c.setFillColor(HexColor(ink));c.drawString(0,117,f"Maximum de l’axe    {fcfa(high)}")
            c.drawRightString(490,117,'Gris    précédente      /      Couleur    sélection')
    story.extend([Chart(),p(f"Intervalles de {data['step']} jour(s), dernière tranche limitée à la date de fin. "
        + (f"Pic sur la période du {data['peak']['month']} avec {fcfa(data['peak']['revenue'])}." if k['orders'] else 'Aucune vente terminée sur la période.'),9)])
    story.extend([PageBreak(),p('02    Activité commerciale et charges',18,True)])
    def group(label,qs,field,amount='total',limit=5):
        heading(label)
        fields=['customer_id'] if field=='customer__name' else (['product_id'] if field=='product__name' else [])
        items=qs.values(field,*fields).annotate(n=Count('pk'),v=Sum(amount)).order_by('-v',field)[:limit]
        if not items:
            story.append(p('Aucune donnée exploitable sur la période.'))
            return
        table(['Libellé','Lignes' if field=='product__name' else 'Opérations','Montant'],[[r[field] or 'Non renseigné',fmtint(r['n']),fcfa(r['v'])] for r in items],[252,92,154])
    group('Principaux canaux de vente',sales,'channel',limit=4)
    group('Cinq premiers clients identifiés',sales.filter(customer__company=company),'customer__name',limit=5)
    group('Cinq principaux produits vendus',lines,'product__name',F('quantity')*F('unit_price'))
    group('Principaux postes de dépenses',company.expenses.filter(date__range=(start,end)),'category','amount',4)
    story.extend([Spacer(1,9),p('Classement par montant décroissant. Les produits reposent sur les lignes détaillées. Les ventes anonymes sont exclues du classement des clients.',9)])
    story.extend([PageBreak(),p('03    Diagnostic et priorités',18,True)])
    score=data['score']
    heading('Performance mesurée')
    if score['available']:
        story.append(p(f"Score partiel de {score['global_score']:.1f}/100 sur {score['coverage']} % du barème. Les dimensions sans données sont exclues.".replace('.',',',1)))
        for rule in score['rules']:
            story.extend([Spacer(1,5),p(f"{rule['name']}  ·  {rule['value']:.0f}/100    {rule['rule']}",9)])
    else:
        story.append(p('Données insuffisantes pour calculer le score.'))
    heading(f"Situation opérationnelle au {timezone.localdate():%d/%m/%Y}")
    story.append(p(f"{k['stock_count']} références suivies, {fmtint(data['stock_total'])} unités, {k['low_stock']} références au seuil ou en dessous. "
                   f"{data['products_untracked']} produits actifs sans inventaire." if k['stock_count'] else 'Inventaire à renseigner.'))
    if k['has_objective']:
        story.append(p(f"Avancement de l’objectif actif en fin de période : {k['objective_perf']:.1f} %."))
    heading('Alertes actives et actions proposées')
    if data['alerts']:
        levels={'critical':'Haute','warning':'Moyenne','info':'Information'}
        table(['Situation','Priorité','Action'],[[a.title,levels.get(a.severity,'Suivi'),a.action] for a in data['alerts']],[176,75,247])
    else:
        story.append(p('Aucune alerte ouverte.'))
    if data['recommendations']:
        heading('Recommandations de gestion')
        for r in data['recommendations']:
            story.append(p('•  '+r.action,10))
    heading('Méthode et limites')
    story.append(p('Le résultat estimé correspond au chiffre d’affaires des ventes terminées, diminué du coût des ventes et des dépenses enregistrées. Les coûts absents peuvent majorer la marge. Les jours sans vente terminée sont comptés à zéro. Le stock, les alertes et les recommandations reflètent la situation à la création du document. Ce bilan de gestion ne constitue pas un bilan comptable certifié.',9))
    doc.build(story,onFirstPage=page,onLaterPages=page)
    out.seek(0)
    return out
