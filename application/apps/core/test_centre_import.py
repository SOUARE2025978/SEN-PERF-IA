import io
import re
import zipfile

from django.contrib.auth.models import User
from django.core.cache import caches
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from . import import_center as ic
from .import_parsing import parse_day, parse_number
from .models import Company, Customer, Expense, Membership, Product, Sale, Stock


def xlsx_bytes(sheets):
    wb = Workbook(); wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()


def up(name, content):
    return SimpleUploadedFile(name, content if isinstance(content, bytes) else content.encode('utf-8'))


@override_settings(IMPORT_SYNC=True)
class CentreImportTests(TestCase):
    PRODUITS = [['Référence article', 'Désignation', 'Prix de vente', 'Coût d’achat'], ['P1', 'Riz brisé', '12 500 FCFA', 9000], ['P2', 'Huile', '1.500', 900]]
    VENTES = [['Réf facture', 'Date facture', 'Référence article', 'Qté', 'PU'], ['F1', '03/11/2026', 'P1', 2, 12500], ['F1', '03/11/2026', 'P2', 1, 1500],
              ['F2', '2026-11-04', 'P1', 1, 12500], ['F3', '04/11/2026', 'ZZZ', 1, 100]]

    def setUp(self):
        caches['imports'].clear()
        self.user = User.objects.create_user('imp', password='MotDePasse-Solide-42')
        self.co = Company.objects.create(name='Import SARL')
        Membership.objects.create(user=self.user, company=self.co, role='admin')
        self.client.force_login(self.user)

    def analyse(self, *files):
        r = self.client.post(reverse('imports'), {'action': 'analyser', 'fichiers': list(files)})
        self.assertEqual(r.status_code, 200)
        return r

    def confirmer(self, r, extra=None):
        key = r.context['lot']['key']
        data = {'action': 'confirmer', 'lot': key}
        for u in r.context['lot']['units']:
            data[f"u{u['id']}_include"] = '1'
            data[f"u{u['id']}_dataset"] = u['dataset']
            data[f"u{u['id']}_mode"] = u['mode']
            for f in u['fields']:
                data[f"u{u['id']}_map_{f['key']}"] = f['source']
        data.update(extra or {})
        return self.client.post(reverse('imports'), data, follow=True), key

    def test_classeur_a_plusieurs_feuilles_reconnu_et_importe_dans_le_bon_ordre(self):
        classeur = xlsx_bytes({'Ventes': self.VENTES, 'Catalogue': self.PRODUITS})
        r = self.analyse(up('donnees.xlsx', classeur))
        units = r.context['lot']['units']
        self.assertEqual([u['dataset'] for u in units], ['products', 'sales'])
        self.assertTrue(all(u['confidence'] == 'certain' for u in units))
        self.assertEqual(Product.objects.count(), 0)          # le contrôle n'écrit rien
        self.assertEqual(Sale.objects.count(), 0)
        ventes = units[1]['result']
        self.assertEqual((ventes['created'], ventes['rejected']), (3, 1))
        r2, key = self.confirmer(r)
        self.assertEqual(Product.objects.count(), 2)
        self.assertEqual(Sale.objects.count(), 2)
        self.assertEqual(Product.objects.get(sku='P1').sale_price, 12500)      # « 12 500 FCFA »
        self.assertEqual(Product.objects.get(sku='P2').sale_price, 1500)       # « 1.500 » = 1 500 F CFA
        self.assertContains(r2, 'Importation partielle')
        self.assertNotContains(r2, 'importées avec succès')

    def test_lignes_refusees_telechargeables_avec_motif_et_valeurs_d_origine(self):
        r = self.analyse(up('p.xlsx', xlsx_bytes({'Produits': self.PRODUITS})), up('v.csv', 'Réf facture;Date facture;Référence article;Qté;PU\nF3;04/11/2026;ZZZ;1;100\n'))
        r2, key = self.confirmer(r)
        resp = self.client.get(reverse('import_batch_rejects', args=[key]))
        self.assertEqual(resp.status_code, 200)
        wb = load_workbook(io.BytesIO(resp.content)); ws = wb['Lignes refusées']
        ligne = [c.value for c in ws[2]]
        self.assertIn('Référence produit inconnue', ligne[3]); self.assertIn('ZZZ', ligne)

    def test_reimport_ne_cree_pas_de_doublons(self):
        r, _ = self.confirmer(self.analyse(up('p.csv', 'sku;nom;prix;cout\nP1;Riz;500;300\n')))
        r, _ = self.confirmer(self.analyse(up('p.csv', 'sku;nom;prix;cout\nP1;Riz;500;300\n')))
        self.assertEqual(Product.objects.count(), 1)
        self.assertContains(r, 'ignorée')

    def test_mise_a_jour_d_un_produit_existant(self):
        self.confirmer(self.analyse(up('p.csv', 'sku;nom;prix;cout\nP1;Riz;500;300\n')))
        r, _ = self.confirmer(self.analyse(up('p2.csv', 'sku;nom;prix;cout\nP1;Riz;650;300\n')))
        self.assertEqual(Product.objects.get(sku='P1').sale_price, 650)
        self.assertEqual(r.context['bilan']['summary']['updated'], 1)

    def test_apostrophes_dans_les_en_tetes(self):
        r = self.analyse(up('p.csv', "Réf article;Désignation;Prix vente;Prix d'achat\nP1;Riz;500;300\n"))
        self.assertEqual(r.context['lot']['units'][0]['mapping']['cost_price'], "Prix d'achat")
        self.assertEqual(r.context['lot']['blocked'], 0)

    def test_confirmation_bloquee_tant_qu_un_tableau_est_incomplet(self):
        r = self.analyse(up('p.csv', 'sku;nom;prix\nP1;Riz;500\n'))      # coût d'achat absent
        self.assertEqual(r.context['lot']['blocked'], 1)
        self.assertContains(r, 'ne peut pas encore être importé')
        self.assertContains(r, 'disabled')

    def test_variations_de_noms_de_colonnes_et_nom_acheteur(self):
        r = self.analyse(up('clients.csv', 'Code client;Nom acheteur;Ville\nC1;Awa Fall;Dakar\n'))
        u = r.context['lot']['units'][0]
        self.assertEqual(u['dataset'], 'customers'); self.assertEqual(u['mapping']['name'], 'Nom acheteur')

    def test_type_ambigu_ou_inconnu_demande_confirmation(self):
        r = self.analyse(up('x.csv', 'machin;truc\n1;2\n'))
        u = r.context['lot']['units'][0]
        self.assertEqual(u['confidence'], 'inconnu'); self.assertFalse(u['ready'])
        self.assertContains(r, 'Nature non reconnue')

    def test_total_de_ligne_remplace_le_prix_unitaire(self):
        self.confirmer(self.analyse(up('p.csv', 'sku;nom;prix;cout\nP1;Riz;500;300\n')))
        r = self.analyse(up('v.csv', 'reference;date;sku;qte;montant total\nV1;2026-01-05;P1;4;2000\n'))
        self.assertEqual(r.context['lot']['units'][0]['dataset'], 'sales')
        self.confirmer(r)
        self.assertEqual(Sale.objects.get(reference='V1').total, 2000)

    def test_memorisation_des_associations(self):
        r = self.analyse(up('p.csv', 'ID;Libellé article;Tarif;Prix revient\nP1;Riz;500;300\n'))
        key = r.context['lot']['key']
        u = r.context['lot']['units'][0]
        data = {'action': 'confirmer', 'lot': key, 'u0-0_include': '1', 'u0-0_dataset': 'products', 'u0-0_mode': 'ajouter',
                'u0-0_map_sku': 'ID', 'u0-0_map_name': 'Libellé article', 'u0-0_map_sale_price': 'Tarif', 'u0-0_map_cost_price': 'Prix revient'}
        self.client.post(reverse('imports'), data, follow=True)
        r2 = self.analyse(up('p2.csv', 'ID;Libellé article;Tarif;Prix revient\nP2;Huile;900;700\n'))
        m = r2.context['lot']['units'][0]['mapping']
        self.assertEqual((m['sku'], m['sale_price'], m['cost_price']), ('ID', 'Tarif', 'Prix revient'))

    def test_remplacement_exige_une_confirmation_explicite(self):
        self.confirmer(self.analyse(up('d.csv', 'date;nature;montant\n2026-01-01;Loyer;1000\n2026-01-02;Transport;500\n')))
        r = self.analyse(up('d2.csv', 'date;nature;montant\n2026-02-01;Eau;300\n'))
        key = r.context['lot']['key']
        base = {'action': 'confirmer', 'lot': key, 'u0-0_include': '1', 'u0-0_dataset': 'expenses', 'u0-0_mode': 'remplacer',
                'u0-0_map_expense_date': 'date', 'u0-0_map_expense_category': 'nature', 'u0-0_map_amount': 'montant'}
        resp = self.client.post(reverse('imports'), base, follow=True)
        self.assertEqual(Expense.objects.count(), 2)          # pas de confirmation : rien n'est remplacé
        base['u0-0_confirm_replace'] = '1'
        self.client.post(reverse('imports'), base, follow=True)
        self.assertEqual(list(Expense.objects.values_list('category', flat=True)), ['Eau'])

    def test_historique_consultation_et_suppression_d_un_import(self):
        r, _ = self.confirmer(self.analyse(up('d.csv', 'date;nature;montant\n2026-01-01;Loyer;1000\n')))
        job = self.co.imports.get()
        self.assertEqual(Expense.objects.get().import_job_id, job.pk)
        page = self.client.get(reverse('imports'))
        self.assertContains(page, 'd.csv'); self.assertContains(page, reverse('import_delete', args=[job.pk]))
        self.assertContains(self.client.get(reverse('dataset_browse', args=['expenses']) + f'?lot={job.pk}'), 'Loyer')
        self.client.post(reverse('import_delete', args=[job.pk]))          # sans case cochée
        self.assertEqual(Expense.objects.count(), 1)
        self.client.post(reverse('import_delete', args=[job.pk]), {'confirmer': '1'})
        self.assertEqual(Expense.objects.count(), 0)
        job.refresh_from_db(); self.assertEqual(job.status, 'supprime')

    def test_suppression_bloquee_si_des_ventes_d_un_autre_import_dependent_des_produits(self):
        self.confirmer(self.analyse(up('p.csv', 'sku;nom;prix;cout\nP1;Riz;500;300\n')))
        self.confirmer(self.analyse(up('v.csv', 'reference;date;sku;qte;pu\nV1;2026-01-05;P1;1;500\n')))
        produits = self.co.imports.get(dataset_type='products')
        self.assertTrue(ic.deletion_plan(self.co, produits)['blockers'])
        self.client.post(reverse('import_delete', args=[produits.pk]), {'confirmer': '1'})
        self.assertEqual(Product.objects.count(), 1)

    def test_donnees_corrigeables_et_exportables(self):
        self.confirmer(self.analyse(up('p.csv', 'sku;nom;prix;cout\nP1;Riz;500;300\n')))
        p = Product.objects.get()
        self.client.post(reverse('record_edit', args=['products', p.pk]), {'name': 'Riz parfumé', 'sale_price': '600', 'cost_price': '300'})
        p.refresh_from_db(); self.assertEqual(p.name, 'Riz parfumé')
        csv_resp = self.client.get(reverse('dataset_export', args=['products', 'csv']))
        self.assertIn('Riz parfumé', csv_resp.content.decode('utf-8'))
        self.assertEqual(self.client.get(reverse('dataset_export', args=['products', 'xlsx'])).status_code, 200)

    def test_cloisonnement_entre_entreprises(self):
        self.confirmer(self.analyse(up('d.csv', 'date;nature;montant\n2026-01-01;Loyer;1000\n')))
        job = self.co.imports.get()
        autre = User.objects.create_user('autre', password='MotDePasse-Solide-42')
        co2 = Company.objects.create(name='Autre'); Membership.objects.create(user=autre, company=co2, role='admin')
        self.client.force_login(autre)
        self.assertEqual(self.client.get(reverse('import_job_report', args=[job.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('import_delete', args=[job.pk]), {'confirmer': '1'}).status_code, 404)
        self.assertNotContains(self.client.get(reverse('dataset_browse', args=['expenses'])), 'Loyer')
        r = self.client.post(reverse('imports'), {'action': 'controler', 'lot': 'cle-inconnue'})
        self.assertContains(r, 'expiré')

    def test_securite_format_macros_et_taille(self):
        r = self.analyse(up('virus.exe', b'MZ'))
        self.assertContains(r, 'Format non autorisé')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('[Content_Types].xml', '<x/>'); z.writestr('xl/vbaProject.bin', b'macro')
        r = self.analyse(up('macro.xlsx', buf.getvalue()))
        self.assertContains(r, 'macros')
        r = self.analyse(up('faux.xlsx', b'ceci n est pas un classeur'))
        self.assertContains(r, 'Signature')

    def test_json_structure_a_plusieurs_ensembles(self):
        import json
        data = {'produits': [{'sku': 'P1', 'nom': 'Riz', 'prix': 500, 'cout': 300}], 'clients': [{'code': 'C1', 'nom': 'Awa'}]}
        r = self.analyse(up('tout.json', json.dumps(data)))
        self.assertEqual(sorted(u['dataset'] for u in r.context['lot']['units']), ['customers', 'products'])

    def test_modeles_excel_sans_donnees_d_exemple(self):
        resp = self.client.get(reverse('import_templates'))
        wb = load_workbook(io.BytesIO(resp.content))
        self.assertIn('Produits', wb.sheetnames)
        self.assertEqual(wb['Produits'].max_row, 1)

    def test_progression_et_bilan(self):
        r, key = self.confirmer(self.analyse(up('d.csv', 'date;nature;montant\n2026-01-01;Loyer;1000\n')))
        state = self.client.get(reverse('import_progress', args=[key])).json()
        self.assertEqual(state['state'], 'done'); self.assertEqual(state['percent'], 100)
        self.assertContains(r, 'importées avec succès')
        self.assertContains(r, reverse('import_batch_report', args=[key]))

    def test_alertes_et_tableau_de_bord_actualises_apres_import(self):
        self.confirmer(self.analyse(up('p.csv', 'sku;nom;prix;cout\nP1;Riz;500;300\n')))
        self.confirmer(self.analyse(up('s.csv', 'sku;stock disponible;stock minimum\nP1;0;5\n')))
        self.assertTrue(self.co.alerts.filter(code='stock_rupture', resolved=False).exists())


class ParsingTests(TestCase):
    def test_nombres(self):
        for brut, attendu in [('12 500', 12500), ('12.500 FCFA', 12500), ('1 234,50', 1234.5), ('1,234.50', 1234.5), ('XOF 1 200', 1200), ('0.5', 0.5)]:
            self.assertEqual(float(parse_number(brut, 'x')), attendu, brut)
        with self.assertRaises(ValueError): parse_number('abc', 'x')

    def test_dates(self):
        from datetime import date
        for brut, attendu in [('01/03/2026', date(2026, 3, 1)), ('2026-03-01', date(2026, 3, 1)), ('1-3-26', date(2026, 3, 1)), ('12 janvier 2026', date(2026, 1, 12))]:
            self.assertEqual(parse_day(brut), attendu, brut)
        with self.assertRaises(ValueError): parse_day('31/02/2026')
