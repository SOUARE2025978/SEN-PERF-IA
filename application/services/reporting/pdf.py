from io import BytesIO

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

from apps.core.templatetags.senperf_format import fcfa, fmtint


def _decimal(value):
    return f'{value:.1f}'.replace('.', ',')


def report_summary(kpis, score):
    score_label = f"Score partiel {_decimal(score['global_score'])}/100" if score['available'] else 'Score non évalué'
    margin = 'à vérifier' if kpis.get('quality',{}).get('cost_checks') else fcfa(kpis['margin'])
    return f"CA {fcfa(kpis['revenue'])} · Marge brute {margin} · {score_label}"


def report_pdf(company, report, kpis, score, historical=False, accent='#166047'):
    if not historical:
        from services.analytics.dashboard import window_data
        from .bilan import dossier
        data=window_data(company,report.period_end,(report.period_end-report.period_start).days+1)
        data.update(k=kpis,score=score)
        return dossier(company,data,accent,'Rapport de performance')
    buffer = BytesIO()
    doc = canvas.Canvas(buffer, pagesize=A4)
    doc.setTitle(f'{report.title} — {company.name}')
    doc.setAuthor('SEN-PERF AI')
    width, height = A4
    margin = 44
    ink, muted, rule = (HexColor(color) for color in ('#173b33', '#40584e', '#cfdbd5'))
    doc.setFillColor(HexColor(accent))
    doc.rect(0, height-68, width, 68, stroke=0, fill=1)
    doc.setFillColorRGB(1, 1, 1)
    doc.setFont('Helvetica-Bold', 18)
    doc.drawString(margin, height-42, 'SEN-PERF AI')
    doc.setFont('Helvetica', 11)
    doc.drawRightString(width-margin, height-40, 'Rapport de performance')
    y = height-104

    def paragraph(text, size=11, bold=False, color=ink):
        nonlocal y
        font = 'Helvetica-Bold' if bold else 'Helvetica'
        doc.setFillColor(color)
        doc.setFont(font, size)
        for line in simpleSplit(text, font, size, width - 2*margin):
            doc.drawString(margin, y, line)
            y -= size + 6

    paragraph(company.name, 20, bold=True)
    paragraph(f'Du {report.period_start:%d/%m/%Y} au {report.period_end:%d/%m/%Y}', color=muted)
    if historical:
        paragraph('PDF reconstitué à partir du journal actuellement disponible pour ces dates. Le fichier d’origine n’a pas été conservé.', color=muted)
    y -= 14
    paragraph('Résultats sur la période', 14, bold=True, color=HexColor(accent))
    metrics = [
        ('Chiffre d’affaires', fcfa(kpis['revenue'])),
        ('Marge brute', fcfa(kpis['margin'])),
        ('Taux de marge brute', _decimal(kpis['margin_rate']) + ' %' if kpis['revenue'] else 'Non calculable'),
        ('Dépenses enregistrées', fcfa(kpis['expenses'])),
        ('Résultat estimé après dépenses', fcfa(kpis['estimated_result'])),
        ('Ventes terminées', fmtint(kpis['orders'])),
        ('Panier moyen', fcfa(kpis['avg_basket']) if kpis['orders'] else 'Aucune vente'),
        ('Clients actifs identifiés', fmtint(kpis['active_customers'])),
    ]
    for label, value in metrics:
        doc.setFillColor(ink)
        doc.setFont('Helvetica', 11)
        doc.drawString(margin, y, label)
        doc.setFont('Helvetica-Bold', 11)
        doc.drawRightString(width-margin, y, value)
        doc.setStrokeColor(rule)
        doc.line(margin, y-10, width-margin, y-10)
        y -= 32
    y -= 10
    paragraph('Performance', 14, bold=True, color=HexColor(accent))
    if historical:
        paragraph('Le score au moment de la génération du rapport est inconnu.')
    elif score['available']:
        paragraph(f"Score partiel {_decimal(score['global_score'])}/100 · couverture du barème {score['coverage']} %.")
    else:
        paragraph('Score non évalué. Les données disponibles ne permettent pas de calculer une note.')
    doc.showPage()
    doc.save()
    buffer.seek(0)
    return buffer
