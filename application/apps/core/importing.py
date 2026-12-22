"""Lecteurs spécialisés, contrôle des fichiers et import idempotent des lignes."""
import csv
import io
import json
import zipfile
from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify
from django.db.models import Sum, F
from django.core.exceptions import ValidationError
from openpyxl import load_workbook
from .models import ImportJob, Product, Customer, Sale, SaleLine, Category, Stock, StockMovement, Expense, ColumnAssociation
from .import_parsing import parse_number, parse_day, has_format_noise, matrix_to_records

MAX_BYTES=10*1024*1024
MAX_ROWS=25000
ALLOWED=('csv','tsv','txt','xlsx','xls','ods','json','xml')
REQUIRED={'products':['sku','name','sale_price','cost_price'],'customers':['code','name'],'sales':['reference','date','product_sku','quantity','unit_price'],
          'stock':['sku','stock_quantity'],'expenses':['expense_date','expense_category','amount'],
          'sale_customers':['reference','customer_code']}

OPTIONAL = {'products': ['category','unit'], 'customers': ['city', 'phone', 'email'], 'sales': ['customer_code', 'line_total','unit_cost','channel'],
            'stock': ['min_quantity'], 'expenses': ['expense_label'], 'sale_customers': []}

# Noms de colonnes reconnus automatiquement (ordre = priorité). Les fichiers réels n'ont presque jamais
# les en-têtes exacts du modèle : sans cette reconnaissance, l'utilisateur doit tout associer à la main.
SYNONYMS = {
    'products': {
        'unit': ['unit','unite','unite_de_vente','conditionnement'],
        'sku': ['sku', 'reference_produit', 'reference_article', 'reference', 'ref', 'ref_produit', 'ref_article', 'code_produit', 'code_article', 'code', 'id_produit'],
        'name': ['name', 'nom', 'nom_produit', 'nom_du_produit', 'designation', 'libelle', 'produit', 'article', 'description', 'intitule'],
        'sale_price': ['sale_price', 'prix_de_vente', 'prix_vente', 'pvu', 'prix', 'prix_unitaire', 'price', 'tarif'],
        'cost_price': ['cost_price', 'cout_d_achat', 'cout_achat', 'cout_unitaire', 'cout', 'prix_achat', 'prix_d_achat', 'purchase_price', 'cost'],
        'category': ['category', 'categorie', 'famille', 'rayon', 'type'],
    },
    'customers': {
        'code': ['code', 'code_client', 'reference', 'ref', 'id_client', 'client_id', 'numero_client'],
        'name': ['name', 'nom', 'nom_client', 'nom_du_client', 'nom_acheteur', 'acheteur', 'client', 'raison_sociale', 'designation'],
        'city': ['city', 'ville', 'localite', 'commune'],
        'phone': ['phone', 'telephone', 'tel', 'mobile', 'portable'],
        'email': ['email', 'e_mail', 'mail', 'courriel', 'adresse_e_mail', 'adresse_email'],
    },
    'sales': {
        'reference': ['reference_de_vente', 'reference_vente', 'ref_vente', 'reference_facture', 'ref_facture', 'numero', 'numero_vente', 'num_vente', 'n_vente', 'numero_facture', 'num_facture', 'n_facture', 'no_facture', 'facture', 'id_vente', 'vente', 'reference', 'ref'],
        'date': ['date_de_vente', 'date_vente', 'date_facture', 'date_de_facture', 'date_transaction', 'date', 'jour'],
        'product_sku': ['product_sku', 'reference_produit', 'reference_article', 'ref_article', 'sku', 'code_produit', 'code_article', 'produit', 'article', 'reference'],
        'quantity': ['quantity', 'quantite', 'quantite_vendue', 'qte', 'qte_vendue', 'qty', 'nombre', 'nb'],
        'unit_cost': ['unit_cost','cout_unitaire_historique','cout_unitaire','cout_achat_unitaire','prix_achat_unitaire','prix_de_revient_unitaire','cout_d_achat','cost_price','cout_achat','prix_achat','prix_d_achat'],
        'channel': ['channel','canal','canal_vente','canal_de_vente','sales_channel','mode_de_vente'],
        'unit_price': ['unit_price', 'prix_unitaire', 'pu', 'p_u', 'prix_de_vente', 'prix_vente', 'prix', 'price'],
        'customer_code': ['customer_code', 'code_client', 'client', 'id_client', 'client_id'],
        'line_total': ['line_total', 'montant_total', 'montant_ligne', 'total_ligne', 'ca', 'chiffre_d_affaires', 'montant', 'total', 'valeur'],
    },
    'sale_customers': {
        'reference': ['reference_de_vente', 'reference_vente', 'ref_vente', 'reference_facture', 'ref_facture', 'numero', 'numero_vente', 'num_vente', 'numero_facture', 'facture', 'id_vente', 'vente', 'reference', 'ref'],
        'customer_code': ['customer_code', 'code_client', 'client', 'id_client', 'client_id', 'numero_client'],
    },
    'stock': {
        'sku': ['sku', 'reference_produit', 'reference', 'ref', 'code_produit', 'code_article', 'code'],
        'stock_quantity': ['stock_quantity', 'stock_disponible', 'stock_actuel', 'quantite_en_stock', 'stock', 'quantite_disponible', 'qte_stock', 'quantite', 'qte', 'quantity'],
        'min_quantity': ['min_quantity', 'stock_minimum', 'stock_min', 'seuil_alerte', 'seuil', 'minimum'],
    },
    'expenses': {
        'expense_date': ['expense_date', 'date_depense', 'date_de_la_depense', 'date', 'jour'],
        'expense_category': ['expense_category', 'nature', 'categorie', 'category', 'type', 'rubrique', 'poste'],
        'amount': ['amount', 'montant', 'montant_fcfa', 'total', 'valeur', 'somme'],
        'expense_label': ['expense_label', 'libelle', 'label', 'description', 'designation', 'detail', 'objet'],
    },
}


def _slug(value):
    # « Prix d'achat » et « Prix d’achat » doivent donner le même identifiant que « prix_d_achat ».
    text = str(value).replace("'", '_').replace('’', '_').replace('`', '_').replace('´', '_')
    return slugify(text).replace('-', '_')


def suggest_mapping(headers, dataset_type, company=None):
    """Associe chaque champ à la colonne du fichier qui lui correspond le mieux (une colonne ne sert qu'une fois).
    Les associations déjà confirmées par l'entreprise sont essayées en premier."""
    by_slug = {}
    for col in headers:
        by_slug.setdefault(_slug(col), col)
    remembered = {}
    if company is not None:
        for row in ColumnAssociation.objects.filter(company=company, dataset_type=dataset_type):
            remembered[row.field] = row.header_slug
    used, chosen = set(), {}
    for field in REQUIRED[dataset_type] + OPTIONAL[dataset_type]:
        candidates = ([remembered[field]] if field in remembered else []) + SYNONYMS[dataset_type].get(field, []) + [_slug(FIELD_LABELS[field])]
        chosen[field] = ''
        for name in candidates:
            col = by_slug.get(name)
            if col is not None and col not in used:
                chosen[field] = col
                used.add(col)
                break
    return chosen


def effective_required(dataset_type, mapping):
    """Champs obligatoires. Pour les ventes, un montant total de ligne remplace le prix unitaire s'il est absent."""
    required = list(REQUIRED[dataset_type])
    if dataset_type == 'sales' and not mapping.get('unit_price') and mapping.get('line_total'):
        required[required.index('unit_price')] = 'line_total'
    return required


_INDICES_NOM = {'sales': ('vente', 'facture', 'transaction', 'ca'), 'products': ('produit', 'article', 'catalogue'),
                'customers': ('client', 'acheteur'), 'stock': ('stock', 'inventaire'), 'expenses': ('depense', 'charge', 'frais')}
LABELS_JEUX = {'sales': 'Ventes', 'products': 'Produits', 'customers': 'Clients', 'stock': 'Stocks', 'expenses': 'Dépenses',
               'sale_customers': 'Clients des ventes'}


def detect_dataset(headers, name='', company=None):
    """Identifie la nature des données à partir des colonnes (et, à égalité, du nom du fichier ou de l'onglet).

    Retourne {'dataset', 'confidence' ('certain' | 'a_confirmer' | 'inconnu'), 'mapping', 'missing', 'candidates'}.
    La décision repose sur des règles déterministes ; rien n'est envoyé à un service externe."""
    hint = _slug(name)
    scored = []
    for ds in ('sales', 'products', 'customers', 'stock', 'expenses'):
        mapping = suggest_mapping(headers, ds, company)
        req = effective_required(ds, mapping)
        got = sum(1 for f in req if mapping.get(f))
        opt = sum(1 for f in OPTIONAL[ds] if mapping.get(f))
        bonus = 1 if any(w in hint for w in _INDICES_NOM[ds]) else 0
        scored.append({'dataset': ds, 'mapping': mapping, 'got': got, 'total': len(req), 'opt': opt, 'complete': got == len(req),
                       'missing': [f for f in req if not mapping.get(f)], 'bonus': bonus})
    scored.sort(key=lambda r: (r['complete'], r['got'], r['bonus'], r['opt']), reverse=True)
    best = scored[0]
    if best['got'] == 0:
        return {'dataset': '', 'confidence': 'inconnu', 'mapping': {}, 'missing': [], 'candidates': [r['dataset'] for r in scored]}
    rivals = [r for r in scored[1:] if r['complete'] == best['complete'] and r['got'] == best['got'] and r['bonus'] == best['bonus']]
    certain = best['complete'] and not rivals
    return {'dataset': best['dataset'], 'confidence': 'certain' if certain else 'a_confirmer', 'mapping': best['mapping'],
            'missing': best['missing'], 'candidates': [r['dataset'] for r in scored]}


def remember_mapping(company, dataset_type, mapping):
    for field, header in mapping.items():
        if header:
            ColumnAssociation.objects.update_or_create(company=company, dataset_type=dataset_type, field=field,
                                                       defaults={'header_slug': _slug(header)})
FIELD_LABELS = {'unit_cost':'Coût unitaire historique','channel':'Canal de vente','unit':'Unité de vente','category': 'Catégorie', 'city': 'Ville', 'phone': 'Téléphone', 'email': 'Adresse e-mail', 'sku': 'Référence produit', 'name': 'Nom', 'sale_price': 'Prix de vente', 'cost_price': 'Coût d’achat',
                'code': 'Code client', 'reference': 'Référence de vente', 'date': 'Date de vente',
                'customer_code': 'Code client', 'product_sku': 'Référence produit', 'quantity': 'Quantité',
                'unit_price': 'Prix unitaire', 'min_quantity': 'Stock minimum', 'stock_quantity': 'Stock disponible',
                'expense_date': 'Date de la dépense', 'expense_category': 'Nature de la dépense', 'amount': 'Montant',
                'expense_label': 'Libellé', 'line_total': 'Montant total de la ligne'}

def validate_upload(file):
    ext=Path(file.name).suffix.lower().lstrip('.')
    if ext not in ALLOWED: raise ValidationError('Format non autorisé.')
    if file.size>MAX_BYTES: raise ValidationError('Fichier supérieur à 10 Mo.')
    start=file.read(8);file.seek(0)
    if ext in ('xlsx','ods') and not (start.startswith(b'PK\x03\x04') and zipfile.is_zipfile(file)):
        file.seek(0);raise ValidationError('Signature du fichier bureautique invalide.')
    if ext in ('xlsx','ods'):
        file.seek(0)
        with zipfile.ZipFile(file) as archive:
            names = [i.filename.lower() for i in archive.infolist()]
            if any(n.endswith('vbaproject.bin') or '/macros/' in n or n.startswith('basic/') for n in names):
                file.seek(0);raise ValidationError('Ce classeur contient des macros, qui ne sont pas acceptées. Enregistrez-le sans macros.')
            if sum(i.file_size for i in archive.infolist()) > 200*1024*1024:
                file.seek(0);raise ValidationError('Classeur trop volumineux une fois décompressé.')
    if ext=='xls' and not start.startswith(bytes.fromhex('D0CF11E0A1B11AE1')): raise ValidationError('Signature XLS invalide.')
    file.seek(0)
    return ext

def _decode(raw):
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        # Excel (Windows) enregistre les CSV « français » en Windows-1252 : on le lit au lieu de refuser le fichier.
        text = raw.decode('cp1252', errors='replace')
    if '\x00' in text:
        raise ValueError('Caractère nul non autorisé.')
    return text


def _read_delimited(file, delimiter=None):
    text = _decode(file.read()); file.seek(0)
    delim = delimiter
    if not delim:
        try: delim = csv.Sniffer().sniff(text[:4096], delimiters=',;\t|').delimiter
        except csv.Error: delim = ';'
    return [('Données', matrix_to_records(list(csv.reader(io.StringIO(text), delimiter=delim)), MAX_ROWS))]


def _read_xlsx(file):
    wb = load_workbook(file, read_only=True, data_only=True)
    sheets = []
    try:
        for ws in wb.worksheets:
            if getattr(ws, 'sheet_state', 'visible') != 'visible':
                continue
            matrix = []
            for index, row in enumerate(ws.iter_rows(values_only=True)):
                matrix.append(row)
                if index > MAX_ROWS + 40:
                    break
            records = matrix_to_records(matrix, MAX_ROWS)
            if records:
                sheets.append((ws.title, records))
    finally:
        wb.close()
    return sheets


def _read_xls(file):
    import xlrd
    wb = xlrd.open_workbook(file_contents=file.read()); file.seek(0)
    sheets = []
    for sheet in wb.sheets():
        matrix = [[xlrd.xldate_as_datetime(c.value, wb.datemode) if c.ctype == xlrd.XL_CELL_DATE else c.value for c in sheet.row(i)]
                  for i in range(min(sheet.nrows, MAX_ROWS + 41))]
        records = matrix_to_records(matrix, MAX_ROWS)
        if records:
            sheets.append((sheet.name, records))
    return sheets


def _read_ods(file):
    from odf.opendocument import load
    from odf.table import Table, TableRow, TableCell
    from odf.text import P
    from odf.teletype import extractText
    doc = load(file); file.seek(0)
    sheets = []
    for table in doc.spreadsheet.getElementsByType(Table):
        matrix = []
        for row in table.getElementsByType(TableRow):
            record = []
            for cell in row.getElementsByType(TableCell):
                text = ' '.join(extractText(p) for p in cell.getElementsByType(P))
                value = cell.getAttribute('datevalue') or cell.getAttribute('value') or text
                record.extend([value] * min(int(cell.getAttribute('numbercolumnsrepeated') or 1), 64))
            if not any(str(v).strip() for v in record):
                continue    # LibreOffice termine la feuille par des millions de lignes vides répétées
            matrix.extend([record] * min(int(row.getAttribute('numberrowsrepeated') or 1), MAX_ROWS + 1))
            if len(matrix) > MAX_ROWS + 41:
                break
        records = matrix_to_records(matrix, MAX_ROWS)
        if records:
            sheets.append((table.getAttribute('name') or 'Feuille', records))
    return sheets


def _read_json(file):
    data = json.loads(_decode(file.read())); file.seek(0)
    def valid(x): return isinstance(x, list) and x and all(isinstance(r, dict) for r in x)
    if valid(data):
        return [('Données', data)]
    if isinstance(data, dict) and data and all(valid(v) for v in data.values()):   # {"ventes": [...], "produits": [...]}
        return [(str(k), v) for k, v in data.items()]
    raise ValueError('JSON : liste d’objets (ou objet de listes) attendue.')


def _read_xml(file):
    from defusedxml.ElementTree import parse
    root = parse(file).getroot(); file.seek(0)
    return [('Données', [{el.tag: el.text for el in row} for row in root])]


def read_workbook(file):
    """Lit toutes les feuilles d'un fichier : retourne [(nom de la feuille, enregistrements)]."""
    ext = validate_upload(file)
    reader = {'csv': _read_delimited, 'tsv': lambda f: _read_delimited(f, '\t'), 'txt': _read_delimited, 'xlsx': _read_xlsx,
              'xls': _read_xls, 'ods': _read_ods, 'json': _read_json, 'xml': _read_xml}[ext]
    sheets = []
    for name, rows in reader(file):
        if len(rows) > MAX_ROWS:
            raise ValidationError(f'Limite de {MAX_ROWS:,} lignes dépassée dans « {name} ».'.replace(',', ' '))
        if rows and all(isinstance(x, dict) for x in rows):
            sheets.append((name, rows))
    if not sheets:
        raise ValidationError('Le fichier est vide ou ne contient aucun tableau lisible.')
    return sheets


def read_data(file):
    """Premier tableau du fichier (compatibilité)."""
    return read_workbook(file)[0][1]

def preview(file, dataset_type, mapping=None):
    if dataset_type not in REQUIRED:
        raise ValidationError('Type de données inconnu.')
    rows = read_data(file)
    headers = list(dict.fromkeys(key for row in rows for key in row if key is not None and str(key).strip()))
    required = REQUIRED[dataset_type]
    fields = required + OPTIONAL[dataset_type]
    selected = suggest_mapping(headers, dataset_type)
    if mapping is not None:
        selected.update({key: source if source in headers else '' for key, source in mapping.items() if key in fields})
    missing = []
    mapped = all(selected[key] for key in required)
    if mapped:
        for index, row in enumerate(rows, 2):
            if any(row.get(source) is None or not str(row[source]).strip() for source in (selected[key] for key in required)):
                missing.append(f'Ligne {index} : valeur obligatoire manquante.')
    return {'headers': headers, 'mapping': selected, 'rows': rows[:20],
            'table_rows': [[row.get(col, '') for col in headers] for row in rows[:20]],
            'fields': [{'key': key, 'label': FIELD_LABELS[key], 'source': selected[key], 'required': key in required} for key in fields],
            'count': len(rows), 'invalid': len(missing), 'errors': missing[:20],
            'mapped': mapped, 'filename': Path(file.name).name}


def _number(value, message):
    return parse_number(value, message)


def _price(value):
    error = 'Le prix doit être un montant positif ou nul, avec deux décimales au maximum.'
    amount = _number(value, error)
    if amount < 0 or amount >= 10**12 or amount != amount.quantize(Decimal('0.01')):
        raise ValueError(error)
    return amount.quantize(Decimal('0.01'))


def _quantity(value):
    error = 'La quantité doit être un entier positif.'
    number = _number(value, error)
    if number <= 0 or number > 2147483647 or number != number.to_integral_value():
        raise ValueError(error)
    return int(number)


def _stock_level(value, message='La quantité en stock doit être un entier positif ou nul.'):
    number = _number(value, message)
    if number < 0 or number > 2147483647 or number != number.to_integral_value():
        raise ValueError(message)
    return int(number)


def _expense_amount(value):
    amount = _price(value)
    if amount <= 0:
        raise ValueError('Le montant doit être supérieur à zéro.')
    return amount


def _sale_day(raw):
    day = _parse_day(raw)
    if day > timezone.localdate():
        raise ValueError('Une vente réalisée ne peut pas être datée dans le futur.')
    return day


def _parse_day(raw):
    return parse_day(raw)


def _import_sale(company, row, seen, job=None):
    price = _price(row['unit_price'])
    cost = _price(row['unit_cost']) if row.get('unit_cost') not in (None,'') else None
    channel=' '.join(str(row.get('channel') or '').split())
    if len(channel)>50:
        raise ValueError('Le canal dépasse 50 caractères.')
    quantity = _quantity(row['quantity'])
    day = _sale_day(row['date'])
    lookups = seen.setdefault('__lookups__', {})   # un fichier répète les mêmes produits et clients : on ne les relit pas à chaque ligne
    customer = None
    if row.get('customer_code') not in (None, ''):
        code = str(row['customer_code']).strip()
        if ('c', code) not in lookups:
            lookups[('c', code)] = company.customers.filter(code=code).first()
        customer = lookups[('c', code)]
        if customer is None:
            raise ValueError('Code client inconnu. Importez ce client avant sa vente, ou laissez la colonne client vide.')
    if ('p', row['product_sku']) not in lookups:
        lookups[('p', row['product_sku'])] = company.products.filter(sku=row['product_sku']).first()
    product = lookups[('p', row['product_sku'])]
    if product is None:
        raise ValueError('Référence produit inconnue. Importez ce produit avant sa vente.')
    reference = Sale._meta.get_field('reference').clean(row['reference'], None)
    sale, created = Sale.objects.select_for_update().get_or_create(company=company, reference=reference,
        defaults={'customer': customer, 'channel':channel or 'Non renseigné', 'date': day, 'total': 0, 'cost_total': 0, 'import_job': job})
    if not created and (sale.date != day or sale.customer_id != (customer.pk if customer else None)):
        raise ValueError('Cette référence de vente est déjà associée à une autre date ou à un autre client.')
    if not created and channel and channel.casefold()!=sale.channel.casefold() and sale.channel!='Non renseigné' and not sale.lines.filter(historical_verified=False).exists():
        raise ValueError('Deux canaux différents pour la même vente. Vérifiez le document source.')
    # Idempotence : on ignore une ligne seulement si elle existait AVANT cet import (ré-import du même fichier).
    # Deux lignes identiques dans un même fichier sont deux lignes de vente légitimes et sont toutes conservées.
    key = (sale.pk, product.pk, quantity, price)
    if key not in seen:
        seen[key] = {'before': sale.lines.filter(product=product, quantity=quantity, unit_price=price).count(), 'n': 0}
    seen[key]['n'] += 1
    if seen[key]['n'] <= seen[key]['before']:
        existing=sale.lines.filter(product=product,quantity=quantity,unit_price=price).order_by('pk')[seen[key]['n']-1]
        changed_fields=[]
        if channel and (sale.channel=='Non renseigné' or not existing.historical_verified):
            sale.channel=channel
            changed_fields.append('channel')
        if cost and (not existing.historical_verified or not existing.unit_cost):
            existing.unit_cost=cost
            existing.historical_verified=True
            existing.save(update_fields=['unit_cost','historical_verified'])
            sale.cost_total=sale.lines.aggregate(v=Sum(F('quantity')*F('unit_cost')))['v']
            if sale.cost_total>=10**14:
                raise ValueError('Le coût total dépasse le montant accepté.')
            changed_fields.append('cost_total')
        if cost is not None and cost != existing.unit_cost:
            raise ValueError('Coût différent sur une ligne déjà importée. Contrôlez le lot avant remplacement.')
        if changed_fields:
            sale.save(update_fields=changed_fields+['updated_at'])
            return 'updated'
        return 'duplicate'
    if cost is None or not cost:
        seen['missing_cost']=seen.get('missing_cost',0)+1
    if not channel:
        seen['missing_channel']=seen.get('missing_channel',0)+1
    sale.lines.create(product=product, quantity=quantity, unit_price=price, unit_cost=cost or Decimal(0))
    totals = sale.lines.aggregate(revenue=Sum(F('quantity') * F('unit_price')),
                                 cost=Sum(F('quantity') * F('unit_cost')))
    if any(value >= 10**14 for value in totals.values()):
        raise ValueError('Le total de la vente dépasse le montant accepté.')
    sale.total, sale.cost_total = totals['revenue'], totals['cost']
    sale.save(update_fields=['total', 'cost_total'])
    return 'created'


def _import_stock(company, row, seen, job=None):
    """Fixe le stock d'un produit à la quantité du fichier (un état des stocks remplace l'inventaire précédent).

    Un fichier multi-agences contient une ligne par produit et par agence : les lignes d'un même produit
    sont additionnées au sein d'un même import. Réimporter le même fichier donne le même résultat."""
    quantity = _stock_level(row['stock_quantity'])
    minimum = _stock_level(row['min_quantity'], 'Le stock minimum doit être un entier positif ou nul.') if row.get('min_quantity') not in (None, '') else None
    product = company.products.filter(sku=row['sku']).first()
    if product is None:
        raise ValueError('Référence produit inconnue. Importez ce produit avant son stock.')
    entry = seen.get(product.pk)
    if entry is None:
        stock, created = Stock.objects.select_for_update().get_or_create(company=company, product=product, defaults={'import_job': job})
        entry = seen[product.pk] = {'stock': stock, 'before': stock.quantity, 'total': 0, 'minimum': None, 'product': product, 'created': created}
    entry['total'] += quantity
    if minimum is not None:
        entry['minimum'] = (entry['minimum'] or 0) + minimum
    if entry['total'] > 2147483647:
        raise ValueError('Le stock total de ce produit dépasse la valeur acceptée.')
    stock = entry['stock']
    stock.quantity = entry['total']
    if entry['minimum'] is not None:
        stock.min_quantity = entry['minimum']
    stock.save()
    return 'created' if entry['created'] else 'updated'


def _finish_stock(company, seen):
    today = timezone.localdate()
    for entry in seen.values():
        delta = entry['stock'].quantity - entry['before']
        if delta:
            StockMovement.objects.create(company=company, product=entry['product'], date=today,
                                         movement_type='adjustment', quantity=delta, reason='Import d’un état des stocks')


def _import_expense(company, row, seen, job=None):
    day = _parse_day(row['expense_date'])
    amount = _expense_amount(row['amount'])
    category = Expense._meta.get_field('category').clean(row['expense_category'], None)
    label = Expense._meta.get_field('label').clean(row.get('expense_label') or category, None)
    # Même principe que pour les ventes : seules les lignes déjà présentes AVANT cet import sont ignorées.
    key = (day, category, label, amount)
    if key not in seen:
        seen[key] = {'before': company.expenses.filter(date=day, category=category, label=label, amount=amount).count(), 'n': 0}
    seen[key]['n'] += 1
    if seen[key]['n'] <= seen[key]['before']:
        return 'duplicate'
    Expense.objects.create(company=company, date=day, category=category, label=label, amount=amount, import_job=job)
    return 'created'


def _import_sale_customer(company, row, job=None):
    """Rattache un client à une vente déjà importée (le détail des ventes ne mentionne pas toujours le client)."""
    sale = company.sales.filter(reference=str(row['reference']).strip()).first()
    if sale is None:
        raise ValueError('Vente inconnue. Importez d’abord le détail de ces ventes.')
    customer = company.customers.filter(code=str(row['customer_code']).strip()).first()
    if customer is None:
        raise ValueError('Code client inconnu. Importez ce client avant de le rattacher à ses ventes.')
    if sale.customer_id == customer.pk:
        return 'duplicate'
    sale.customer = customer
    sale.save(update_fields=['customer'])
    return 'updated'


def _import_record(company, dataset_type, row, seen, job=None):
    """Retourne 'created', 'updated' ou 'duplicate' (déjà présent, identique : rien n'est écrit)."""
    if dataset_type == 'sale_customers':
        return _import_sale_customer(company, row, job)
    if dataset_type == 'sales':
        return _import_sale(company, row, seen, job)
    if dataset_type == 'stock':
        return _import_stock(company, row, seen, job)
    if dataset_type == 'expenses':
        return _import_expense(company, row, seen, job)
    is_product = dataset_type == 'products'
    model, key_field = (Product, 'sku') if is_product else (Customer, 'code')
    key = model._meta.get_field(key_field).clean(row[key_field], None)
    fingerprint=tuple(sorted((k,str(v)) for k,v in row.items()))
    if key in seen:
        if seen[key]!=fingerprint:
            raise ValueError("Référence répétée avec des valeurs différentes dans ce fichier.")
        return 'duplicate'
    defaults = {'name': model._meta.get_field('name').clean(row['name'], None)}
    if is_product:
        if row.get('unit'):
            defaults['unit']=Product._meta.get_field('unit').clean(str(row['unit']),None)
        defaults.update(sale_price=_price(row['sale_price']), cost_price=_price(row['cost_price']))
        if row.get('category'):
            category = Category._meta.get_field('name').clean(row['category'], None)
            defaults['category'], _ = Category.objects.get_or_create(company=company, name=category)
    else:
        for field in ('phone', 'email', 'city'):
            if row.get(field):
                defaults[field] = model._meta.get_field(field).clean(row[field], None)
    existing = model.objects.select_for_update().filter(company=company, **{key_field: key}).first()
    if existing is None:
        initial = dict(defaults)
        if is_product and 'category' not in initial:
            initial['category'] = Category.objects.get_or_create(company=company, name='Import')[0]
        model.objects.create(company=company, **{key_field: key}, import_job=job, **initial)
        return 'created'
    changed = {f: v for f, v in defaults.items() if getattr(existing, f) != v}
    if not changed:
        return 'duplicate'
    for field, value in changed.items():
        setattr(existing, field, value)
    existing.save()
    return 'updated'


DATASET_PURGE_KEY = {'sales': 'sales', 'products': 'products', 'customers': 'customers', 'stock': 'stock', 'expenses': 'expenses'}
BATCH_SIZE = 200


def import_rows(company, user, dataset_type, rows, mapping=None, *, filename='', sheet='', mode='ajouter', batch='',
                progress=None, remember=True):
    """Importe les lignes d'un tableau déjà lu. Un tableau = une transaction : tout ou rien en cas d'incident technique ;
    une ligne invalide est refusée seule (conservée avec son motif) sans bloquer les autres."""
    if dataset_type not in REQUIRED:
        raise ValidationError('Type de données inconnu.')
    fields = REQUIRED[dataset_type] + OPTIONAL[dataset_type]
    headers = list(dict.fromkeys(key for row in rows for key in row if key is not None and str(key).strip()))
    auto = suggest_mapping(headers, dataset_type, company)
    if mapping is not None:
        auto.update({key: (source if source in headers else '') for key, source in mapping.items() if key in fields})
    required = effective_required(dataset_type, auto)
    job = ImportJob.objects.create(company=company, user=user, dataset_type=dataset_type, filename=Path(filename or 'import').name[:255],
                                   sheet=sheet[:120], batch=batch, mode=mode, stage='enregistrement', status='running',
                                   rows_total=len(rows), progress_total=len(rows))
    def report(done, stage='enregistrement'):
        if progress:
            progress(job, done, len(rows), stage)
    seen = {} if dataset_type in ('sales', 'stock', 'expenses','products','customers') else set()
    errors, rejets = [], []
    counts = {'created': 0, 'updated': 0, 'duplicate': 0}
    missing = 0
    first_day = last_day = None
    corrected = 0
    noise = 0
    try:
        with transaction.atomic():
            if mode == 'remplacer' and dataset_type in DATASET_PURGE_KEY:
                from . import donnees
                donnees.supprimer(company, DATASET_PURGE_KEY[dataset_type], refresh=False)
            for index, row in enumerate(rows, 2):
                normalized = {key: row.get(source) for key, source in auto.items() if source}
                changed = any(isinstance(v,str) and v.strip()!=v for v in normalized.values())
                normalized = {key: value.strip() if isinstance(value, str) else value for key, value in normalized.items()}
                for money in ('unit_price', 'line_total', 'amount', 'sale_price', 'cost_price','unit_cost'):
                    if has_format_noise(normalized.get(money)):
                        changed=True
                        noise += 1
                def reject(reason):
                    errors.append(f'Ligne {index} : {reason}')
                    rejets.append({'ligne': index, 'motif': reason, 'valeurs': {k: ('' if v is None else str(v)) for k, v in row.items()}})
                if any(normalized.get(key) in ('', None) for key in required):
                    missing += 1
                    absent = [FIELD_LABELS[k] for k in required if normalized.get(k) in ('', None)]
                    reject('valeur obligatoire manquante (' + ', '.join(absent) + ').')
                else:
                    try:
                        # Une ligne refusée ne doit laisser ni vente ni catégorie intermédiaire.
                        with transaction.atomic():
                            if dataset_type == 'sales' and normalized.get('unit_price') in (None, ''):
                                qty = _quantity(normalized['quantity'])
                                changed=True
                                normalized['unit_price'] = (_price(normalized['line_total']) / qty).quantize(Decimal('0.01'))
                            if dataset_type=='sales' and normalized.get('line_total') not in (None,''):
                                qty = _quantity(normalized['quantity'])
                                if abs(_price(normalized['unit_price'])*qty-_price(normalized['line_total'])) > Decimal('0.005')*qty:
                                    raise ValueError('Total incompatible avec la quantité et le prix unitaire.')
                            outcome = _import_record(company, dataset_type, normalized, seen, job)
                        if dataset_type in ('products','customers'):
                            key=normalized['sku' if dataset_type=='products' else 'code']
                            seen[str(key)]=tuple(sorted((k,str(v)) for k,v in normalized.items()))
                        counts[outcome] += 1
                        corrected += int(changed and outcome!='duplicate')
                        if outcome != 'duplicate' and dataset_type in ('sales', 'expenses'):
                            day = _parse_day(normalized['date' if dataset_type == 'sales' else 'expense_date'])
                            first_day, last_day = min(first_day or day, day), max(last_day or day, day)
                    except (ValueError, ValidationError) as exc:
                        detail = ' '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc)
                        reject(detail)
                if (index - 1) % BATCH_SIZE == 0:
                    report(index - 1)
            if mode=='remplacer' and (errors or not (counts['created']+counts['updated'])):
                raise ValidationError(f"Remplacement annulé. Données conservées. {len(errors)} ligne(s) refusée(s). " + ' '.join(errors[:3]))
            if dataset_type == 'stock':
                _finish_stock(company, seen)
    except Exception as exc:
        ImportJob.objects.filter(pk=job.pk).update(status='failed', stage='',
            details={'erreur': 'L’import de ce tableau a été annulé : aucune donnée n’a été modifiée.', 'technique': type(exc).__name__})
        raise
    valid = counts['created'] + counts['updated']
    notes = []
    ignored=[str(h) for h in headers if h not in auto.values()]
    if ignored:
        notes.append('Colonnes non utilisées · '+', '.join(ignored)[:500])
    if dataset_type=='sales':
        if seen.get('missing_cost'):
            notes.append(f"{seen['missing_cost']} ligne(s) sans coût historique positif. Marge et simulations suspendues pour les périodes concernées.")
        if seen.get('missing_channel'):
            notes.append(f"{seen['missing_channel']} ligne(s) sans canal explicite. Aucune attribution automatique à une boutique.")
    if noise:
        notes.append(f'{noise} montant(s) lu(s) malgré un séparateur de milliers ou une mention de devise (FCFA, XOF).')
    if valid:
        transaction.on_commit(lambda: refresh_analyses(company.pk, dataset_type))
    status = 'completed' if not errors else ('partial' if valid or counts['duplicate'] else 'failed')
    job.rows_valid, job.duplicates, job.missing_values = valid, counts['duplicate'], missing
    job.quality_score = round(100 * (valid + counts['duplicate']) / len(rows), 1) if rows else 0
    if dataset_type=='sales' and valid:
        job.quality_score=min(job.quality_score,round(100*(1-max(seen.get('missing_cost',0),seen.get('missing_channel',0))/valid),1))
    job.status, job.stage, job.progress_done = status, '', len(rows)
    job.details = {'corrected': corrected, 'errors': errors[:50], 'rejected': len(errors), 'created': counts['created'], 'updated': counts['updated'],
                   'periode': [first_day.isoformat(), last_day.isoformat()] if first_day else None,
                   'rejets': rejets[:2000], 'colonnes': headers, 'notes': notes, 'mapping': {k: v for k, v in auto.items() if v}}
    job.save()
    if remember and valid:
        remember_mapping(company, dataset_type, {k: v for k, v in auto.items() if v})
    report(len(rows), 'termine')
    return job


@transaction.atomic
def run_import(company, user, dataset_type, file, mapping=None):
    """Importe le premier tableau d'un fichier (interface historique)."""
    if dataset_type not in REQUIRED:
        raise ValidationError('Type de données inconnu.')
    return import_rows(company, user, dataset_type, read_data(file), mapping, filename=Path(file.name).name)


def refresh_analyses(company_id, dataset_type):
    """Après un import réussi, tout ce qui dépend des données est recalculé : l'utilisateur voit tout de suite
    ses chiffres dans le tableau de bord, les stocks, les finances, les anomalies et les recommandations."""
    import logging
    from .models import Company
    from services.analytics.dashboard import clear_company_dashboard
    from services.analytics.kpis import compute_kpis
    from services.analytics.recommendations import refresh_recommendations
    from services.analytics.anomalies import detect_expense_anomalies
    try:
        clear_company_dashboard(company_id)
        company = Company.objects.get(pk=company_id)
        if dataset_type in ('sales', 'stock', 'expenses', 'products', 'sale_customers'):
            refresh_recommendations(company, compute_kpis(company, timezone.localdate()))
        if dataset_type == 'expenses':
            detect_expense_anomalies(company)
        clear_company_dashboard(company_id)
    except Exception:
        logging.getLogger(__name__).exception('Actualisation des analyses après import impossible')
