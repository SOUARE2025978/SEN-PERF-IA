"""Centre d'importation : analyse de plusieurs fichiers, contrôle simulé, exécution suivie, rapports et gestion des imports.

Étapes : analyser (lecture, reconnaissance, simulation annulée) -> confirmer -> exécuter en arrière-plan avec progression
réelle -> rapport. Chaque tableau (feuille) est importé dans sa propre transaction ; les lignes invalides sont refusées
une à une et conservées avec leur motif pour correction.
"""
import json
import logging
import shutil
import threading
import time
from io import BytesIO
from pathlib import Path
from secrets import token_urlsafe

from django.conf import settings
from django.core.cache import caches
from django.core.exceptions import ValidationError
from django.core.files.base import File
from django.db import connections, transaction
from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from . import importing as imp
from .models import ImportJob

log = logging.getLogger(__name__)
ORDER = ['products', 'customers', 'stock', 'sales', 'sale_customers', 'expenses']   # ordre des dépendances
MAX_FILES = 10
SIMULATION_MAX_ROWS = 4000
LIFETIME = 24 * 3600
ETAPES = {'lecture': 'Lecture du fichier', 'reconnaissance': 'Reconnaissance des données', 'verification': 'Vérification',
          'enregistrement': 'Enregistrement', 'termine': 'Terminé'}


def _root():
    root = Path(settings.BASE_DIR) / '.imports_pending'
    root.mkdir(exist_ok=True)
    return root


def _purge_old():
    for item in _root().iterdir():
        try:
            if time.time() - item.stat().st_mtime > LIFETIME:
                shutil.rmtree(item, ignore_errors=True) if item.is_dir() else item.unlink(missing_ok=True)
        except OSError:
            continue


def store_upload(company, user, uploads):
    """Enregistre les fichiers envoyés dans un dossier temporaire propre au lot. Retourne la clé du lot."""
    if not uploads:
        raise ValidationError('Sélectionnez au moins un fichier.')
    if len(uploads) > MAX_FILES:
        raise ValidationError(f'Vous pouvez importer {MAX_FILES} fichiers à la fois.')
    _purge_old()
    key = token_urlsafe(18)
    folder = _root() / key
    folder.mkdir()
    files = []
    try:
        for i, upload in enumerate(uploads):
            imp.validate_upload(upload)
            target = folder / f'f{i}'
            with target.open('xb') as out:
                for chunk in upload.chunks():
                    out.write(chunk)
            files.append({'name': Path(upload.name).name[:255], 'path': target.name})
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    (folder / 'manifest.json').write_text(json.dumps({'company': company.pk, 'user': user.pk, 'files': files, 'created': time.time()}), encoding='utf-8')
    return key


def load_manifest(key, company, user):
    folder = _root() / str(key)
    if not key or not key.replace('-', '').replace('_', '').isalnum() or not folder.is_dir():
        raise ValidationError('Ce lot d’import a expiré. Sélectionnez de nouveau vos fichiers.')
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    if manifest['company'] != company.pk or manifest['user'] != user.pk:
        raise ValidationError('Ce lot d’import appartient à un autre compte ou à une autre entreprise.')
    return folder, manifest


def _field_rows(dataset, mapping):
    required = imp.effective_required(dataset, mapping)
    return [{'key': f, 'label': imp.FIELD_LABELS[f], 'source': mapping.get(f, ''), 'required': f in required}
            for f in imp.REQUIRED[dataset] + imp.OPTIONAL[dataset] if f in required or f in imp.OPTIONAL[dataset] or True]


def build_lot(company, user, key, post=None):
    """Relit les fichiers du lot et construit l'état des tableaux, avec les choix de l'utilisateur s'il y en a."""
    folder, manifest = load_manifest(key, company, user)
    units, errors = [], []
    for fi, info in enumerate(manifest['files']):
        try:
            with (folder / info['path']).open('rb') as stream:
                sheets = imp.read_workbook(File(stream, name=info['name']))
        except ValidationError as exc:
            errors.append({'file': info['name'], 'message': ' '.join(exc.messages)}); continue
        except Exception:
            log.exception('Lecture impossible : %s', info['name'])
            errors.append({'file': info['name'], 'message': 'Ce fichier ne peut pas être lu. Vérifiez son format et son contenu.'}); continue
        for si, (sheet, rows) in enumerate(sheets):
            uid = f'{fi}-{si}'
            headers = list(dict.fromkeys(k for r in rows for k in r if k is not None and str(k).strip()))
            stem = Path(info['name']).stem + ' ' + sheet
            detection = imp.detect_dataset(headers, stem, company)
            dataset = detection['dataset']
            mapping = dict(detection['mapping'])
            include = detection['confidence'] != 'inconnu'
            mode, confirm_replace = 'ajouter', False
            if post is not None:
                dataset = post.get(f'u{uid}_dataset', dataset)
                if dataset in imp.REQUIRED:
                    base = imp.suggest_mapping(headers, dataset, company)
                    mapping = {f: (post.get(f'u{uid}_map_{f}', base.get(f, '')) if f'u{uid}_map_{f}' in post else base.get(f, ''))
                               for f in imp.REQUIRED[dataset] + imp.OPTIONAL[dataset]}
                    mapping = {f: (c if c in headers else '') for f, c in mapping.items()}
                include = post.get(f'u{uid}_include') == '1'
                mode = post.get(f'u{uid}_mode', 'ajouter') if post.get(f'u{uid}_mode') in ('ajouter', 'remplacer') else 'ajouter'
                confirm_replace = post.get(f'u{uid}_confirm_replace') == '1'
            unit = {'id': uid, 'file': info['name'], 'sheet': sheet if len(sheets) > 1 else '', 'sheet_name': sheet, 'rows': rows,
                    'headers': headers, 'dataset': dataset, 'dataset_label': imp.LABELS_JEUX.get(dataset, ''),
                    'confidence': detection['confidence'] if post is None or dataset == detection['dataset'] else 'a_confirmer',
                    'mapping': mapping, 'count': len(rows), 'include': include, 'mode': mode, 'confirm_replace': confirm_replace,
                    'sample': [[r.get(h, '') for h in headers] for r in rows[:5]]}
            if dataset in imp.REQUIRED:
                unit['fields'] = _field_rows(dataset, mapping)
                unit['missing'] = [imp.FIELD_LABELS[f] for f in imp.effective_required(dataset, mapping) if not mapping.get(f)]
                sources = [c for c in mapping.values() if c]
                unit['duplicate_columns'] = len(sources) != len(set(sources))
            else:
                unit['fields'], unit['missing'], unit['duplicate_columns'] = [], [], False
            unit['ready'] = bool(unit['include'] and dataset in imp.REQUIRED and not unit['missing'] and not unit['duplicate_columns']
                                 and (unit['mode'] != 'remplacer' or unit['confirm_replace']))
            units.append(unit)
    units.sort(key=lambda u: (ORDER.index(u['dataset']) if u['dataset'] in ORDER else 99, u['id']))
    return {'key': key, 'units': units, 'errors': errors, 'total_rows': sum(u['count'] for u in units if u['include'])}


def simulate(company, user, lot):
    """Joue l'import complet dans une transaction annulée : le résumé est exact sans rien écrire."""
    ready = [u for u in lot['units'] if u['ready']]
    total = sum(u['count'] for u in ready)
    lot['simulated'] = total <= SIMULATION_MAX_ROWS
    if not lot['simulated']:
        return lot
    with transaction.atomic():
        for u in ready:
            try:
                with transaction.atomic():
                    job = imp.import_rows(company, user, u['dataset'], u['rows'], u['mapping'], filename=u['file'], sheet=u['sheet_name'],
                                          mode=u['mode'], remember=False)
                d = job.details
                u['result'] = {'corrected': d['corrected'], 'created': d['created'], 'updated': d['updated'], 'duplicates': job.duplicates, 'rejected': d['rejected'],
                               'errors': d['rejets'][:6], 'notes': d['notes'], 'period': d['periode']}
            except Exception as exc:
                log.exception('Simulation impossible')
                u['result'] = {'failed': True, 'message': ' '.join(exc.messages) if isinstance(exc, ValidationError)
                               else 'Ce tableau ne pourra pas être importé : aucune donnée n’a été modifiée.'}
        transaction.set_rollback(True)
    return lot


# --------------------------------------------------------------------------- exécution suivie
def _cache():
    return caches['imports']


def progress_key(key):
    return f'senperf:import:{key}'


def start(company, user, lot, batch_key):
    """Lance l'importation des tableaux prêts. Retourne l'état initial (la progression se lit dans le cache)."""
    ready = [{'id': u['id'], 'file': u['file'], 'sheet': u['sheet_name'], 'dataset': u['dataset'], 'mapping': u['mapping'],
              'mode': u['mode'], 'count': u['count']} for u in lot['units'] if u['ready']]
    if not ready:
        raise ValidationError('Aucun tableau à importer : vérifiez les associations de colonnes.')
    state = {'state': 'running', 'company': company.pk, 'user': user.pk, 'started': time.time(),
             'units': [{'id': r['id'], 'label': f"{r['file']}" + (f" · {r['sheet']}" if len(ready) > 1 and r['sheet'] else ''),
                        'dataset': imp.LABELS_JEUX[r['dataset']], 'status': 'waiting', 'done': 0, 'total': r['count'], 'stage': 'lecture', 'job': None}
                       for r in ready]}
    _cache().set(progress_key(batch_key), state)
    args = (company.pk, user.pk, batch_key, ready)
    if getattr(settings, 'IMPORT_SYNC', False):
        _worker(*args, close=False)
    else:
        threading.Thread(target=_worker, args=args, daemon=True, name=f'import-{batch_key[:6]}').start()
    return state


def _worker(company_id, user_id, batch_key, ready, close=True):
    from django.contrib.auth.models import User
    from .models import Company
    key = progress_key(batch_key)
    state = _cache().get(key)
    try:
        company, user = Company.objects.get(pk=company_id), User.objects.get(pk=user_id)
        folder, manifest = load_manifest(batch_key, company, user)
        files = {m['name']: m['path'] for m in manifest['files']}
        sheets_cache = {}
        for entry, unit_state in zip(ready, state['units']):
            unit_state['status'] = 'running'; unit_state['stage'] = 'lecture'; _cache().set(key, state)
            try:
                if entry['file'] not in sheets_cache:
                    with (folder / files[entry['file']]).open('rb') as stream:
                        sheets_cache[entry['file']] = dict(imp.read_workbook(File(stream, name=entry['file'])))
                rows = sheets_cache[entry['file']][entry['sheet']]
                unit_state['stage'] = 'verification'; _cache().set(key, state)

                def progress(job, done, total, stage, unit_state=unit_state):
                    unit_state.update(done=done, total=total, stage=stage)
                    _cache().set(key, state)
                job = imp.import_rows(company, user, entry['dataset'], rows, entry['mapping'], filename=entry['file'], sheet=entry['sheet'],
                                      mode=entry['mode'], batch=batch_key, progress=progress)
                unit_state.update(status=job.status, job=job.pk, done=job.progress_total, stage='termine',
                                  created=job.details['created'], updated=job.details['updated'], duplicates=job.duplicates,
                                  rejected=job.details['rejected'])
            except Exception as exc:
                log.exception('Import impossible : %s', entry['file'])
                unit_state.update(status='failed', stage='', message=' '.join(exc.messages) if isinstance(exc, ValidationError)
                                  else 'Ce tableau n’a pas pu être importé. Aucune donnée n’a été modifiée ; vous pouvez réessayer.')
            _cache().set(key, state)
        try:
            from services.analytics.automatic import refresh
            refresh(company,force=True)
        except Exception:
            log.exception('Mise à jour des alertes impossible')
        state['state'] = 'done'
    except Exception:
        log.exception('Import interrompu')
        state['state'] = 'failed'
    finally:
        _cache().set(key, state)
        shutil.rmtree(_root() / batch_key, ignore_errors=True)
        if close:
            connections.close_all()


def read_state(batch_key, company):
    state = _cache().get(progress_key(batch_key))
    if not state or state.get('company') != company.pk:
        return None
    units = state['units']
    total = sum(u['total'] for u in units) or 1
    done = sum(min(u['done'], u['total']) for u in units)
    current = next((u for u in units if u['status'] == 'running'), None)
    state = dict(state)
    state.update(percent=min(100, round(100 * done / total)) if state['state'] == 'running' else 100,
                 stage_label=ETAPES.get(current['stage'], '') if current else '', rows_done=done, rows_total=total)
    return state


# --------------------------------------------------------------------------- bilan et exports
def batch_jobs(company, batch_key):
    return list(company.imports.filter(batch=batch_key).order_by('id'))


def summarize(jobs):
    created = sum(j.details.get('created', 0) for j in jobs)
    updated = sum(j.details.get('updated', 0) for j in jobs)
    rejected = sum(j.details.get('rejected', 0) for j in jobs)
    dup = sum(j.duplicates for j in jobs)
    failed = [j for j in jobs if j.status == 'failed']
    if jobs and not rejected and not failed:
        headline, tone = 'Vos données ont été importées avec succès.', 'success'
    elif created or updated:
        headline, tone = 'Importation partielle : une partie seulement de vos données a été importée.', 'warning'
    else:
        headline, tone = 'Aucune donnée n’a été importée.', 'error'
    return {'corrected': sum(j.details.get('corrected',0) for j in jobs), 'headline': headline, 'tone': tone, 'created': created, 'updated': updated, 'duplicates': dup, 'rejected': rejected,
            'files': len({j.filename for j in jobs}), 'when': max((j.created_at for j in jobs), default=None)}


def _safe(value):
    """Neutralise l'interprétation d'une formule par Excel dans un fichier téléchargé."""
    if isinstance(value, str) and value[:1] in ('=', '+', '@') or (isinstance(value, str) and value[:1] == '-' and not value[1:2].isdigit()):
        return "'" + value
    return value


def _xlsx(response_name, sheets):
    wb = Workbook(); wb.remove(wb.active)
    head = PatternFill('solid', fgColor='DDE8E4')
    for title, header, rows in sheets:
        ws = wb.create_sheet(title[:31]); ws.append(header)
        for c in ws[1]:
            c.font = Font(bold=True); c.fill = head
        for r in rows:
            ws.append([_safe(v) for v in r])
        for i, h in enumerate(header, 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = min(max(len(str(h)) + 4, 14), 48)
    buf = BytesIO(); wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="{response_name}"'
    return resp


STATUTS = {'completed': 'Réussi', 'partial': 'Partiel', 'failed': 'Échec', 'running': 'En cours', 'supprime': 'Supprimé'}


def report_response(jobs, name='rapport-import.xlsx'):
    summary = [[j.filename, j.sheet, imp.LABELS_JEUX.get(j.dataset_type, j.dataset_type), j.created_at.strftime('%d/%m/%Y %H:%M'), j.rows_total,
                j.details.get('created', 0), j.details.get('updated', 0), j.duplicates, j.details.get('rejected', 0),
                STATUTS.get(j.status, j.status), ' → '.join(j.details['periode']) if j.details.get('periode') else '',
                ' '.join(j.details.get('notes', [])), j.rows_valid, j.details.get('corrected','Non suivi')] for j in jobs]
    sheets = [('Résumé', ['Fichier', 'Feuille', 'Données', 'Date', 'Lignes lues', 'Ajoutées', 'Mises à jour', 'Ignorées (doublons)', 'Refusées', 'Statut', 'Période', 'Remarques', 'Acceptées', 'Dont corrigées'], summary)]
    sheets += _rejets_sheets(jobs)
    return _xlsx(name, sheets)


def _rejets_sheets(jobs):
    rows, cols = [], []
    for j in jobs:
        for c in j.details.get('colonnes', []):
            if c not in cols:
                cols.append(c)
    for j in jobs:
        for r in j.details.get('rejets', []):
            rows.append([j.filename, j.sheet, r['ligne'], r['motif']] + [r['valeurs'].get(c, '') for c in cols])
    return [('Lignes refusées', ['Fichier', 'Feuille', 'Ligne', 'Motif du refus'] + cols, rows)] if rows else []


def rejects_response(jobs, name='lignes-a-corriger.xlsx'):
    sheets = _rejets_sheets(jobs)
    if not sheets:
        return None
    return _xlsx(name, sheets)


def templates_response():
    """Modèles Excel (en-têtes uniquement : aucune donnée d'exemple susceptible d'être importée par erreur)."""
    modeles = [('Produits', ['Référence produit', 'Nom', 'Prix de vente', 'Coût d’achat', 'Catégorie', 'Unité de vente']),
               ('Clients', ['Code client', 'Nom', 'Ville', 'Téléphone', 'Adresse e-mail']),
               ('Stocks', ['Référence produit', 'Stock disponible', 'Stock minimum']),
               ('Ventes', ['Référence de vente', 'Date de vente', 'Référence produit', 'Quantité', 'Prix unitaire', 'Code client','Coût unitaire historique','Canal de vente']),
               ('Dépenses', ['Date de la dépense', 'Nature de la dépense', 'Montant', 'Libellé'])]
    aide = [['Produits', 'Une ligne par produit. Les prix sont en F CFA.'], ['Clients', 'Une ligne par client ; le code est unique.'],
            ['Stocks', 'Une ligne par produit : la quantité actuellement disponible.'],
            ['Ventes', 'Une ligne par produit vendu ; plusieurs lignes peuvent partager la même référence de vente. Les produits (et clients) doivent exister.'],
            ['Dépenses', 'Une ligne par dépense.'], ['Dates', 'JJ/MM/AAAA ou AAAA-MM-JJ.'],
            ['Montants', '12 500 ou 12500 ou 12.500 F CFA sont acceptés. Pas de formules ni de macros.']]
    return _xlsx('modeles-sen-perf-ai.xlsx', [(n, h, []) for n, h in modeles] + [('Aide', ['Sujet', 'Explication'], aide)])


# --------------------------------------------------------------------------- suppression d'un import
def deletion_plan(company, job):
    """Ce que supprimerait la suppression de cet import, et ce qui l'empêche éventuellement."""
    from .models import Customer, Expense, Product, Sale, SaleLine, Stock
    plan = {'sales': company.sales.filter(import_job=job).count(), 'expenses': company.expenses.filter(import_job=job).count(),
            'products': company.products.filter(import_job=job).count(), 'customers': company.customers.filter(import_job=job).count(),
            'stock': company.stocks.filter(import_job=job).count(), 'blockers': []}
    if plan['products']:
        used = SaleLine.objects.filter(product__company=company, product__import_job=job).exclude(sale__import_job=job).values('product').distinct().count()
        if used:
            plan['blockers'].append(f'{used} produit(s) de cet import sont utilisés par des ventes d’un autre import. Supprimez d’abord ces ventes.')
    plan['total'] = sum(plan[k] for k in ('sales', 'expenses', 'products', 'customers', 'stock'))
    return plan


def delete_import(company, job):
    from .models import SaleLine
    plan = deletion_plan(company, job)
    if plan['blockers']:
        raise ValidationError(' '.join(plan['blockers']))
    with transaction.atomic():
        company.sales.filter(import_job=job).delete()
        company.expenses.filter(import_job=job).delete()
        company.stocks.filter(import_job=job).delete()
        company.customers.filter(import_job=job).delete()
        company.products.filter(import_job=job).delete()
        job.status = 'supprime'
        job.details = {**job.details, 'supprime': True, 'rejets': []}
        job.save()
    imp.refresh_analyses(company.pk, job.dataset_type)
    return plan
