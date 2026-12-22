"""Validation centralisée des réglages de tableau de bord."""
import re
from copy import deepcopy
from django.core.exceptions import ValidationError

# Même nuancier pour l’écran et les documents issus de l’application.
PALETTES = {
    'themes': {
        'teranga': ('#166047', '#173d32', '#f7f7f2'),
        'ocean': ('#1376be', '#102c4f', '#f4f8fe'),
        'baobab': ('#7251b8', '#292246', '#f8f6fb'),
        'sahel': ('#bd7820', '#352918', '#fcf9f3'),
        'corail': ('#bf5364', '#39202b', '#fcf7f8'),
        'nuit': ('#25b884', '#071522', '#101e2d'),
    },
    'tons': {
        'jade': ('#116549', '#78deb1'), 'indigo': ('#51439b', '#c4b5ff'),
        'ambre': ('#794f10', '#f6ce80'), 'framboise': ('#95345b', '#ffadcb'),
    },
}
THEMES = (*PALETTES['themes'], 'personnalise')
CHART_TYPES = {'revenue': ('auto', 'ligne', 'barres', 'aires'), 'categories': ('donut', 'camembert', 'barres'), 'score': ('jauge', 'barres'), 'forecast': ('ligne', 'barres', 'aires')}
WIDGETS = ('revenue', 'score', 'assistant', 'categories', 'forecast', 'alerts', 'recommendations')
DEFAULT = {'version': 1, 'theme': 'teranga', 'lecture': 'standard', 'colors': {'libre': '#166047', 'accent': '#159451', 'sidebar': '#0B1930', 'background': '#F3F7FA'}, 'charts': {'revenue': 'auto', 'categories': 'donut', 'score': 'jauge', 'forecast': 'ligne'}, 'widgets': list(WIDGETS)}
STYLE_CHOICES = {
    'tonalite': ('origine', 'jade', 'indigo', 'ambre', 'framboise', 'libre'),
    'titres': ('classique', 'moderne'),
    'densite': ('standard', 'compacte', 'aeree'),
}
DEFAULT.update({key: values[0] for key, values in STYLE_CHOICES.items()})

COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')

def validate_preferences(data):
    if not isinstance(data, dict) or set(data) - set(DEFAULT): raise ValidationError('Configuration inconnue.')
    if data.get('version', 1) != 1: raise ValidationError('Version de configuration non prise en charge.')
    result = deepcopy(DEFAULT)
    theme = data.get('theme', result['theme'])
    if theme not in THEMES: raise ValidationError('Thème invalide.')
    result['theme'] = theme
    lecture = data.get('lecture', result['lecture'])
    if lecture not in ('standard', 'grande'):
        raise ValidationError('Taille de lecture inconnue.')
    result['lecture'] = lecture
    for key, choices in STYLE_CHOICES.items():
        value = data.get(key, result[key])
        if value not in choices:
            raise ValidationError('Réglage d’apparence inconnu.')
        result[key] = value
    for key in ('colors', 'charts'):
        values = data.get(key, {})
        if not isinstance(values, dict) or set(values) - set(DEFAULT[key]): raise ValidationError(f'Champ {key} invalide.')
        for name, value in values.items():
            if key == 'colors':
                if not isinstance(value, str) or not COLOR.fullmatch(value): raise ValidationError('Couleur invalide : notation hexadécimale requise.')
            elif value not in CHART_TYPES[name]: raise ValidationError('Type de graphique non autorisé.')
            result[key][name] = value
    if 'widgets' in data:
        widgets = data['widgets']
        if not isinstance(widgets, list) or any(not isinstance(x, str) or x not in WIDGETS for x in widgets) or len(set(widgets)) != len(widgets): raise ValidationError('Widgets invalides.')
        result['widgets'] = widgets
    return result


def preferences_for(user):
    from .models import UserPreference
    if not user.is_authenticated:
        return DEFAULT
    values = UserPreference.objects.filter(user=user).values_list('configuration', flat=True).first()
    try:
        return validate_preferences(values or {})
    except (TypeError, ValidationError):
        return DEFAULT


def _rgb(hex_color):
    return tuple(int(hex_color[start:start+2], 16) for start in (1, 3, 5))


def _luminance(rgb):
    factors = []
    for channel in rgb:
        value = channel / 255
        factors.append(value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4)
    return sum(weight * value for weight, value in zip((0.2126, 0.7152, 0.0722), factors))


def print_accent(config):
    """Adapte la couleur du compte au papier blanc et aux en-têtes à texte blanc."""
    theme = config['theme']
    colors = config['colors']
    if theme == 'personnalise':
        brand, background = colors['accent'], colors['background']
    else:
        brand, _, background = PALETTES['themes'][theme]
    tone = config['tonalite']
    if tone == 'libre':
        brand = colors['libre']
    elif tone in PALETTES['tons']:
        lightness = _luminance(_rgb(background)) + 0.05
        dark = 1.05 / lightness > lightness / 0.05
        brand = PALETTES['tons'][tone][int(dark)]
    original = _rgb(brand)
    for step in range(25):
        rgb = tuple(round(channel * (1 - step / 24)) for channel in original)
        if 1.05 / (_luminance(rgb) + 0.05) >= 4.7:
            return '#{:02x}{:02x}{:02x}'.format(*rgb)
    return '#000000'
