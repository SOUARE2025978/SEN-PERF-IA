from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from django.core.exceptions import ValidationError
from .forms import CompanyForm, REGIONS
from .models import Company,Product,Sale,User
from .importing import import_rows
from services.analytics.assistant_engine import answer_question
from services.ml.forecast import run_revenue_forecast


class RevisionTests(TestCase):
    def setUp(self):
        self.co=Company.objects.create(name="Sunu Sarl",sector="Agriculture et agroalimentaire")
        self.u=User.objects.create_user("local")
        self.today=timezone.localdate()

    def test_identite(self):
        f=CompanyForm(dict(name=" SUNU    saRL ",pays="Autre",location="Paris"))
        self.assertIn('name',f.errors)
        self.assertIn('location',f.errors)
        self.assertEqual(set(f.fields),{'name','size','sector','location'})
        self.assertEqual(len(set(REGIONS)),14)

    def test_import(self):
        row=dict(sku='M',name='Maïs sec ',sale_price='500',cost_price='345')
        job=import_rows(self.co,self.u,'products',[row,row,dict(row,sku='B',cost_price='-1')])
        self.assertEqual((job.details['corrected'],job.duplicates,job.details['rejected']),(1,1,1))
        self.assertEqual(self.co.products.count(),1)
        with self.assertRaises(ValidationError):
            import_rows(self.co,self.u,'products',[dict(row,sku='B',cost_price='-1')],mode='remplacer')
        self.assertTrue(self.co.products.filter(sku='M').exists())

    def test_holdout(self):
        Sale.objects.bulk_create([Sale(company=self.co,date=self.today-timedelta(days=n),reference=str(n),total=1000+n,cost_total=500) for n in range(40)])
        first=run_revenue_forecast(self.co)
        self.co.sales.filter(date=self.today).update(total=50000)
        second=run_revenue_forecast(self.co)
        self.assertEqual(first['validation_days'],6)
        self.assertEqual(first['models_compared'],second['models_compared'])
        self.assertNotEqual(first['mae'],second['mae'])
        result=answer_question(self.co,'Bilan des 7 derniers jours',self.today)
        self.assertIn('Effet du panier',result['answer'])
        self.assertIn('Marge brute',result['answer'])

    def test_entetes(self):
        from .import_parsing import matrix_to_records
        with self.assertRaises(ValidationError):
            matrix_to_records([['Nom','NOM '],['A','B']])

    def test_mail_differe_silencieux(self):
        from django.urls import reverse
        from django.test import override_settings
        from .models import ConfirmationEnAttente
        with override_settings(EMAIL_BACKEND='django.core.mail.backends.console.EmailBackend'):
            self.client.post(reverse('register'),dict(first_name='Awa',last_name='Fall',email=' AWA@exemple.sn ',
                password1='Secret-Dakar-2026!',password2='Secret-Dakar-2026!'))
            r=self.client.post(reverse('choisir_identifiant'),{'identifiant':'Awa.Fall'},follow=True)
            self.assertContains(r,'<h1>Connexion</h1>')
            self.assertNotContains(r,'en attente')
            self.assertNotContains(r,'envoyé')
            self.assertTrue(ConfirmationEnAttente.objects.filter(destinataire='awa@exemple.sn').exists())

    def test_comparaison_charges(self):
        for i,amount in [(0,180),(7,100)]:
            day=self.today-timedelta(days=i)
            self.co.expenses.create(date=day,amount=amount,category='Transport')
            self.co.sales.create(reference=str(i),date=day,total=1000,cost_total=300)
        r=answer_question(self.co,'Compare les dépenses sur 7 jours',self.today)
        self.assertIn('Transport',r['answer'])
        self.assertIn('Résultat estimé',r['answer'])
        self.assertIn('+80 F CFA',r['answer'])
