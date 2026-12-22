"""Lecture tolérante des fichiers (tous les onglets) et conversion des montants, quantités et dates.

Principes : on lit ce que l'utilisateur a réellement saisi (espaces, « FCFA », séparateurs de milliers,
formats de dates variés) mais on ne devine jamais une valeur absente ni ambiguë au point de la déformer.
"""
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

MOIS = {'janvier': 1, 'janv': 1, 'fevrier': 2, 'fevr': 2, 'fev': 2, 'mars': 3, 'avril': 4, 'avr': 4, 'mai': 5, 'juin': 6,
        'juillet': 7, 'juil': 7, 'aout': 8, 'septembre': 9, 'sept': 9, 'sep': 9, 'octobre': 10, 'oct': 10,
        'novembre': 11, 'nov': 11, 'decembre': 12, 'dec': 12}


def _ascii(text):
    return ''.join(c for c in unicodedata.normalize('NFD', str(text).lower()) if unicodedata.category(c) != 'Mn')


# ---------------------------------------------------------------- nombres
_DEVISE = re.compile(r'(?i)(f\.?\s?cfa|fcfa|xof|cfa|francs?|f(?=$)|€|\$)')


def parse_number(value, message):
    """Convertit « 12 500 », « 12.500 FCFA », « 1 234,50 », « 1,234.50 » en Decimal. Lève ValueError(message)."""
    if isinstance(value, bool):
        raise ValueError(message)
    if isinstance(value, (int, Decimal)):
        return Decimal(value)
    if isinstance(value, float):
        if value != value or value in (float('inf'), float('-inf')):
            raise ValueError(message)
        return Decimal(repr(value))
    text = str(value).strip().replace('\xa0', '').replace('\u202f', '').replace(' ', '')
    text = _DEVISE.sub('', text)
    if not text:
        raise ValueError(message)
    sign = 1
    if text.startswith('(') and text.endswith(')'):
        sign, text = -1, text[1:-1]
    if text[:1] in '+-':
        sign, text = (-1 if text[0] == '-' else 1) * sign, text[1:]
    if not re.fullmatch(r'[0-9.,]+', text) or not re.search(r'\d', text):
        raise ValueError(message)
    if ',' in text and '.' in text:
        decimal = ',' if text.rfind(',') > text.rfind('.') else '.'
        other = '.' if decimal == ',' else ','
        text = text.replace(other, '').replace(decimal, '.')
    elif text.count(',') > 1 or text.count('.') > 1:
        text = text.replace(',', '').replace('.', '')            # séparateur de milliers répété
    elif ',' in text or '.' in text:
        sep = ',' if ',' in text else '.'
        entier, _, fraction = text.partition(sep)
        if len(fraction) == 3 and entier not in ('', '0'):
            text = entier + fraction                              # « 12.500 » : milliers (le FCFA n'a pas de décimales)
        else:
            text = (entier or '0') + '.' + fraction
    try:
        number = Decimal(text) * sign
    except InvalidOperation:
        raise ValueError(message) from None
    if not number.is_finite():
        raise ValueError(message)
    return number


def has_format_noise(value):
    """Vrai si la cellule contenait une mention de devise ou un séparateur de milliers qu'on a dû interpréter."""
    return isinstance(value, str) and bool(_DEVISE.search(value.replace(' ', '')) or re.search(r'\d[ .\u202f\xa0]\d{3}\b', value))


# ---------------------------------------------------------------- dates
def parse_day(raw):
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if isinstance(raw, (int, float, Decimal)) and not isinstance(raw, bool):
        if 20000 <= float(raw) <= 80000:                           # numéro de série Excel
            return date(1899, 12, 30) + timedelta(days=int(float(raw)))
        raise ValueError('Date invalide. Utilisez JJ/MM/AAAA ou AAAA-MM-JJ.')
    text = str(raw).strip()
    error = ValueError('Date invalide. Utilisez JJ/MM/AAAA ou AAAA-MM-JJ.')
    if re.fullmatch(r'\d{4,5}(\.0+)?', text) and 20000 <= float(text) <= 80000:
        return date(1899, 12, 30) + timedelta(days=int(float(text)))
    m = re.fullmatch(r'(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T ].*)?', text)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            raise error from None
    m = re.fullmatch(r'(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{2}|\d{4})(?:[T ,]+.*)?', text)
    if m:
        a, b, y = int(m[1]), int(m[2]), int(m[3])
        y = y + 2000 if y < 100 else y
        for day, month in ((a, b), (b, a)):                        # jour d'abord (usage local), mois d'abord si le jour est impossible
            try:
                return date(y, month, day)
            except ValueError:
                continue
        raise error
    m = re.fullmatch(r'(\d{1,2})(?:er)?[-/. ]+([a-zA-Zéèêûôîàù]+)\.?[-/. ,]+(\d{2}|\d{4})', text)
    if m:
        mois = MOIS.get(_ascii(m[2]))
        if mois:
            y = int(m[3]); y = y + 2000 if y < 100 else y
            try:
                return date(y, mois, int(m[1]))
            except ValueError:
                raise error from None
    raise error


# ---------------------------------------------------------------- tableaux
def _blank(cell):
    return cell is None or (isinstance(cell, str) and not cell.strip())


def _is_text(cell):
    return isinstance(cell, str) and bool(cell.strip()) and not re.fullmatch(r'[-+]?[\d\s.,]+', cell.strip())


def matrix_to_records(matrix, max_rows=25000):
    """Transforme une grille de cellules en enregistrements. L'en-tête est la première vraie ligne de titres
    (les lignes de titre ou de logo au-dessus du tableau sont ignorées)."""
    rows = [list(r) for r in matrix if r is not None]
    rows = [r for r in rows if not all(_blank(c) for c in r)]
    header_at = None
    for i, r in enumerate(rows[:20]):
        filled = [c for c in r if not _blank(c)]
        if len(filled) >= 2 and sum(_is_text(c) for c in filled) >= max(2, int(len(filled) * 0.6)) and i + 1 < len(rows):
            header_at = i
            break
    if header_at is None:
        header_at = 0 if rows else None
    if header_at is None or header_at + 1 >= len(rows):
        return []
    seen, headers = {}, []
    for c in rows[header_at]:
        name = '' if _blank(c) else re.sub(r'\s+', ' ', str(c)).strip()
        if name:
            if name.casefold() in seen:
                from django.core.exceptions import ValidationError
                raise ValidationError(f"Colonne répétée « {name} ». Renommez-la pour éviter une association ambiguë.")
            seen[name.casefold()] = True
        headers.append(name)
    records = []
    for r in rows[header_at + 1:header_at + 1 + max_rows + 1]:
        records.append({h: v for h, v in zip(headers, r) if h})
    return records
