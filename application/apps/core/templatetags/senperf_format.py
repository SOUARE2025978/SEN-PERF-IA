from decimal import Decimal, InvalidOperation
from django import template
register = template.Library()

@register.filter
def fcfa(value):
    try:
        num = Decimal(str(value or 0))
        return f'{num:,.0f}'.replace(',', '.') + ' F CFA'
    except (InvalidOperation, ValueError):
        return '—'

@register.filter
def pct(value):
    try:
        num = Decimal(str(value))
        return ('+' if num > 0 else '') + f'{num:.1f}'.replace('.', ',') + ' %'
    except (InvalidOperation, ValueError, TypeError):
        return '—'

@register.filter
def fmtint(value):
    try: return f'{int(value):,}'.replace(',', '.')
    except (TypeError, ValueError): return '—'

@register.filter
def prix_unitaire(value):
    try:
        amount = Decimal(str(value))
        if amount == amount.to_integral_value():
            return fcfa(amount)
        whole, cents = f'{amount:,.2f}'.split('.')
        return whole.replace(',', '.') + ',' + cents + ' F CFA'
    except (InvalidOperation, ValueError, TypeError):
        return '—'


@register.simple_tag
def video_sources():
    """Sources vidéo réellement présentes dans static/video/ (aucune balise <video> sans fichier)."""
    from django.contrib.staticfiles import finders
    from django.templatetags.static import static
    trouvees = []
    for nom, mime in (('banniere-ca.webm', 'video/webm'), ('banniere-ca.mp4', 'video/mp4')):
        if finders.find('video/' + nom):
            trouvees.append({'url': static('video/' + nom), 'mime': mime})
    return trouvees
