from io import BytesIO
from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from apps.core.models import Company, Membership, Product, Category, Customer, Sale, SaleLine, UserPreference
from apps.core.preferences import validate_preferences
from apps.core.importing import run_import, preview
from services.analytics.dashboard import dashboard_data
from services.exporting.dashboard import download
from datetime import date
from django.core.exceptions import ValidationError

class PrefTests(TestCase):
    def setUp(self):
        self.user=User.objects.create_user('prefuser',password='Password!2026')
    def test_save_persistence(self):
        p=UserPreference.objects.create(user=self.user,configuration={'theme':'ocean','charts':{'revenue':'barres'}})
        p.refresh_from_db();self.assertEqual(p.configuration['theme'],'ocean')
        self.assertEqual(p.configuration['charts']['revenue'],'barres')
    def test_lecture_persiste_sur_le_tableau(self):
        company = Company.objects.create(name='Espace de lecture')
        Membership.objects.create(user=self.user, company=company, role='admin')
        self.client.force_login(self.user)
        response = self.client.post('/parametres/enregistrer/', {'lecture': 'grande'}, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertContains(self.client.get('/dashboard/'), 'data-lecture="grande"')

    def test_lecture_ancienne_configuration_et_valeur_invalide(self):
        self.assertEqual(validate_preferences({'theme': 'ocean'})['lecture'], 'standard')
        with self.assertRaises(ValidationError):
            validate_preferences({'lecture': 'inconnue'})

    def test_reject_script(self):
        with self.assertRaises(ValidationError):validate_preferences({'colors':{'accent':'red;url(http://bad)'}})
    def test_reject_unknown_chart(self):
        with self.assertRaises(ValidationError):validate_preferences({'charts':{'score':'camembert'}})

class ImportExportTests(TestCase):
    def setUp(self):
        self.user=User.objects.create_user('export',password='Password!2026')
        self.co=Company.objects.create(name='Entreprise 1')
        self.other=Company.objects.create(name='Entreprise 2')
        Membership.objects.create(user=self.user,company=self.co,role='admin')
        Product.objects.create(company=self.co,sku='P001',name='Produit',sale_price=1000,cost_price=600)
        Customer.objects.create(company=self.co,code='C001',name='Client')
    def upload(self):
        return SimpleUploadedFile('ventes.csv',b'reference;date;customer_code;product_sku;quantity;unit_price\nV001;2026-10-01;C001;P001;2;1000\n')
    def test_sales_reimport_idempotent(self):
        j1=run_import(self.co,self.user,'sales',self.upload())
        j2=run_import(self.co,self.user,'sales',self.upload())
        self.assertEqual(j1.rows_valid,1);self.assertEqual(j2.duplicates,1)
        self.assertEqual(SaleLine.objects.filter(sale__company=self.co).count(),1)
        self.assertEqual(Sale.objects.get(company=self.co).total,2000)
        self.assertEqual(Sale.objects.filter(company=self.other).count(),0)
    def test_preview(self):
        self.assertEqual(preview(self.upload(),'sales')['count'],1)
    def test_all_export_formats(self):
        data=dashboard_data(self.co,date(2026,10,31))
        for fmt in ('pdf','png','xlsx','csv','json','html'):
            with self.subTest(fmt=fmt):
                r=download(self.co,data,fmt)
                self.assertEqual(r.status_code,200);self.assertTrue(len(r.content)>50)
    def test_export_requires_membership(self):
        c=Client();c.force_login(self.user)
        self.assertEqual(c.get('/tableau-de-bord/export/pdf/').status_code,200)
        self.assertEqual(c.get('/tableau-de-bord/export/bad/').status_code,404)
        c.logout();self.assertEqual(c.get('/tableau-de-bord/export/pdf/').status_code,302)

class FormatSmokeTests(TestCase):
    def test_seven_fixture_readers(self):
        """Le format XLS requiert un exemplaire binaire indépendant non inclus."""
        from pathlib import Path
        from django.conf import settings
        folder=Path(settings.BASE_DIR)/'exemples_8_formats'
        for ext in ('csv','tsv','txt','xlsx','ods','json','xml'):
            with self.subTest(ext=ext):
                with (folder/f'produits.{ext}').open('rb') as fh:
                    from django.core.files.base import File
                    wrapped=File(fh,name=f'produits.{ext}')
                    rows=preview(wrapped,'products')
                    self.assertEqual(rows['count'],1)
                    self.assertEqual(rows['rows'][0]['name'],'Produit de démonstration')

class PersonalisationTests(TestCase):
    def test_anciens_profils_et_nouveaux_choix(self):
        ancien = validate_preferences({'theme': 'nuit'})
        self.assertEqual((ancien['tonalite'], ancien['titres'], ancien['densite']),
                         ('origine', 'classique', 'standard'))
        choix = dict(ancien, tonalite='indigo', titres='moderne', densite='compacte')
        self.assertEqual(validate_preferences(choix), choix)
        for cle in ('tonalite', 'titres', 'densite'):
            with self.subTest(cle=cle), self.assertRaises(ValidationError):
                validate_preferences(dict(choix, **{cle: 'inconnu'}))

class CouleurLibreTests(TestCase):
    def test_export_et_import_couleur_libre(self):
        from django.urls import reverse
        from django.core.files.uploadedfile import SimpleUploadedFile
        from json import dumps
        user = User.objects.create_user('couleurs')
        company = Company.objects.create(name='Entreprise couleurs')
        Membership.objects.create(user=user, company=company, role='admin')
        self.client.force_login(user)
        for theme, color in [('nuit', '#FAFAFA'), ('teranga', '#030303')]:
            data = {'theme': theme, 'tonalite': 'libre', 'colors': {'libre': color}}
            fichier = SimpleUploadedFile('theme.json', dumps(data).encode(), 'application/json')
            self.client.post(reverse('preferences_transfer'), {'file': fichier})
            result = self.client.get(reverse('preferences_transfer')).json()
            self.assertEqual((result['theme'], result['tonalite'], result['colors']['libre']),
                             (theme, 'libre', color))
        with self.assertRaises(ValidationError):
            validate_preferences({'colors': {'libre': '#red'}})
