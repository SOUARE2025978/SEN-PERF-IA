"""Exports autonomes sans navigateur, données filtrées exclusivement par entreprise."""
import csv
import io
import json
from html import escape
from datetime import date
from pathlib import Path
import os
from django.http import HttpResponse
from django.utils import timezone
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import landscape, A4
from reportlab.lib.colors import HexColor
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from apps.core.templatetags.senperf_format import fcfa, fmtint
from PIL import Image, ImageDraw, ImageFont

MIMES={'pdf':'application/pdf','png':'image/png','xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','csv':'text/csv; charset=utf-8','json':'application/json; charset=utf-8','html':'text/html; charset=utf-8'}

def snapshot(company, data):
    from services.analytics.dashboard import window_data
    if 'previous' not in data:
        data=window_data(company,data['k']['end'],(data['k']['end']-data['k']['start']).days+1)

    k = data['k']
    score = data['score']
    start, end = k['start'], k['end']
    days=(end-start).days+1
    reliable_cost = k['orders'] and not k['quality']['cost_checks']
    metrics = [
        ('Chiffre d’affaires', k['revenue'], 'F CFA'), ('Commandes', k['orders'], 'commandes'),
        ('Stock disponible', data['stock_total'] if k['stock_count'] else None, 'articles'),
        ('Clients actifs', k['active_customers'], 'clients'), ('Marge brute', k['margin'] if reliable_cost else None, 'F CFA'),
        ('Panier moyen', k['avg_basket'] if k['orders'] else None, 'F CFA'),
        ('Clients nouveaux', k['new_customers'], 'clients'),
        ('Taux de marge brute', k['margin_rate'] if k['revenue'] and reliable_cost else None, '%'),
        ('Dépenses', k['expenses'] if k['quality']['expense_count'] else None, 'F CFA'),
        ('Résultat estimé', k['estimated_result'] if reliable_cost and k['quality']['expense_count'] and k['orders'] else None, 'F CFA'),
        ('CA précédent', data['previous'], 'F CFA'),
        ('Variation du CA', k['revenue_change'] if data['previous'] else None, '%'),
        ('Moyenne quotidienne',data['daily_average'],'F CFA'),
        ('Références au seuil',k['low_stock'] if k['stock_count'] else None,'références'),
        ('Ventes à coût à vérifier', k['quality']['cost_checks'], 'ventes'),
        ('Couverture du barème',score['coverage'],'%'),
        ('Score partiel', score['global_score'] if score['available'] else None, '/100'),
    ]
    return {
        'entreprise': company.name, 'periode': f'{start} au {end}',
        'periode_indicateurs': {'debut': start.isoformat(), 'fin': end.isoformat(), 'jours': (end - start).days + 1},
        'periode_graphique': {'debut': start.isoformat(), 'fin': end.isoformat(), 'jours': days},
        'inventaire_consulte_le': timezone.localdate().isoformat(),
        'indicateurs': metrics, 'ventes': data['monthly'], 'categories': data['categories'],
        'alertes': [{'titre': a.title, 'niveau': a.severity,'action':a.action} for a in data['alerts']],
        'source': 'Ventes terminées de l’entreprise sélectionnée. Le stock correspond au dernier inventaire renseigné.',
    }


def _period_label(period, unit):
    start = date.fromisoformat(period['debut'])
    end = date.fromisoformat(period['fin'])
    return f"{period[unit]} {unit} · du {start:%d/%m/%Y} au {end:%d/%m/%Y}"


def _display(label, value, unit):
    if value is None:
        return 'Inventaire à renseigner' if label == 'Stock disponible' else 'Non évalué'
    if unit == 'F CFA':
        return fcfa(value)
    if unit == '%': return f'{value:.1f} %'.replace('.',',')
    if unit == '/100':
        return f'{value:.1f}/100'.replace('.', ',')
    if value == 1 and unit in ('commandes', 'clients', 'articles'):
        unit = unit[:-1]
    return fmtint(value) + ' ' + unit


def _csv(snap):
    stream = io.StringIO()
    writer = csv.writer(stream, delimiter=';')
    writer.writerow(['Indicateur', 'Valeur', 'Unité', 'Entreprise', 'Du', 'Au', 'Précision'])
    period = snap['periode_indicateurs']
    name = snap['entreprise']
    if name.lstrip().startswith(('=', '+', '-', '@')):
        name = "'" + name
    for label, value, unit in snap['indicateurs']:
        start, end = period['debut'], period['fin']
        note = _display(label, value, unit) if value is None else ''
        if label == 'Stock disponible':
            start, end = '', snap['inventaire_consulte_le']
            note = note or 'Quantité enregistrée à la consultation'
        shown = str(value).replace('.', ',') if isinstance(value, float) else value  # décimales à la française pour Excel FR
        writer.writerow([label, shown, unit, name, start, end, note])
    return ('\ufeff' + stream.getvalue()).encode('utf-8')


def _xlsx(snap, accent):
    book = Workbook()
    indicators = book.active
    indicators.title = 'Indicateurs'
    indicators.append(['Indicateur', 'Valeur', 'Unité', 'Précision'])
    for label, value, unit in snap['indicateurs']:
        note = _display(label, value, unit) if value is None else ''
        if label == 'Stock disponible' and value is not None:
            note = 'Quantité enregistrée à la consultation'
        indicators.append([label, value, unit, note])
    sales = book.create_sheet('Ventes')
    sales.append(['Intervalle', 'Chiffre d’affaires (F CFA)', 'Commandes','Dates de comparaison','CA précédent (F CFA)'])
    for row in snap['ventes']:
        sales.append([row['month'], row['revenue'], row['orders'],row['prior_label'],row['prior']])
    categories = book.create_sheet('Catégories')
    categories.append(['Catégorie', 'Chiffre d’affaires détaillé (F CFA)'])
    for row in snap['categories']:
        categories.append([row['name'], row['value']])
    alerts = book.create_sheet('Alertes')
    levels = {'critical': 'Critique', 'warning': 'Attention', 'info': 'Information'}
    alerts.append(['Titre', 'Niveau','Action'])
    for alert in snap['alertes']:
        alerts.append([alert['titre'], levels.get(alert['niveau'], alert['niveau']),alert['action']])
    scope = book.create_sheet('Périmètre')
    scope.append(['Paramètre', 'Valeur'])
    scope.append(['Entreprise', snap['entreprise']])
    scope.append(['Période des indicateurs', _period_label(snap['periode_indicateurs'], 'jours')])
    scope.append(['Période du graphique', _period_label(snap['periode_graphique'], 'jours')])
    scope.append(['Inventaire consulté le', date.fromisoformat(snap['inventaire_consulte_le'])])
    scope['B5'].number_format = 'dd/mm/yyyy'
    for sheet in book:
        sheet.freeze_panes = 'A2'
        sheet.auto_filter.ref = sheet.dimensions
        for column in sheet.columns:
            for cell in column:
                if isinstance(cell.value, str):
                    cell.data_type = 's'
            heading = column[0]
            heading.fill = PatternFill('solid', fgColor=accent[1:].upper())
            heading.font = Font(name='Calibri', color='FFFFFF', bold=True)
            width = max(len(str(cell.value or '')) for cell in column) + 3
            sheet.column_dimensions[get_column_letter(heading.column)].width = min(75, max(12, width))
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def _html(snap, accent):
    rows = ''.join(f'<tr><th scope="row">{escape(label)}</th><td>{escape(_display(label,value,unit))}</td></tr>'
                   for label,value,unit in snap['indicateurs'])
    period = _period_label(snap['periode_indicateurs'], 'jours')
    return (f'<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Tableau de bord — SEN-PERF AI</title><style>body{font:16px/1.5 system-ui;max-width:48rem;margin:2rem auto;padding:0 1rem;color:#19342d}'
            'table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:.65rem .35rem;border-bottom:1px solid #cbd7d1}td{text-align:right}'
            f'h1{{color:{accent};overflow-wrap:anywhere}}</style></head><body><main><p>SEN-PERF AI · Tableau de bord</p>'
            f'<h1>{escape(snap["entreprise"])}</h1><p>{period}</p><table><thead><tr><th>Indicateur</th><th>Valeur</th></tr></thead>'
            f'<tbody>{rows}</tbody></table><p>{escape(snap["source"])}</p></main></body></html>').encode('utf-8')


def download(company, data, fmt, accent='#166047'):
    if fmt not in MIMES:
        raise ValueError('Format non pris en charge.')
    if 'previous' not in data:
        from services.analytics.dashboard import window_data
        data=window_data(company,data['k']['end'],(data['k']['end']-data['k']['start']).days+1)
    snap = snapshot(company, data)
    window = _period_label(snap['periode_indicateurs'], 'jours')
    if fmt == 'json':
        content = json.dumps(snap, ensure_ascii=False, indent=2).encode('utf-8')
    elif fmt == 'csv':
        content = _csv(snap)
    elif fmt == 'xlsx':
        content = _xlsx(snap, accent)
    elif fmt == 'html':
        content = _html(snap, accent)
    elif fmt=='pdf':
        from services.reporting.bilan import dossier
        content=dossier(company,data,accent,'Bilan de gestion').getvalue()
    else:
        img=Image.new('RGB',(1280,250+196*((len(snap['indicateurs'])+2)//3)),'#F3F7FA');d=ImageDraw.Draw(img)
        d.rectangle((0,0,1280,133),fill=accent);d.text((60,42),'SEN-PERF AI | TABLEAU DE BORD',fill='#FFFFFF',font=_font(36,True))
        d.text((60,154),snap['entreprise'][:65],fill=accent,font=_font(26,True));d.text((60,195),window,fill='#51677C',font=_font(18))
        for i,(label,value,unit) in enumerate(snap['indicateurs']):
            col=i%3; row=i//3;x=60+col*405;y=250+row*196
            d.rounded_rectangle((x,y,x+380,y+170),radius=20,fill='#FFFFFF',outline='#DFE9EF',width=2)
            d.text((x+22,y+25),label,fill='#536779',font=_font(19));d.text((x+22,y+77),_display(label, value, unit),fill='#0B1930',font=_font(20,True))
        out=io.BytesIO();img.save(out,format='PNG',optimize=True);content=out.getvalue()
    response=HttpResponse(content,content_type=MIMES[fmt]);response['Content-Disposition']=f'attachment; filename="senperf_tableau_de_bord.{fmt}"';response['X-Content-Type-Options']='nosniff';return response

def _font(size,bold=False):
    windows = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    names = [windows / ('segoeuib.ttf' if bold else 'segoeui.ttf'),
             Path('/usr/share/fonts/truetype/dejavu') / ('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf')]
    for name in names:
        if name.is_file():
            return ImageFont.truetype(str(name), size)
    return ImageFont.load_default(size=size)
