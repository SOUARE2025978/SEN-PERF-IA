from datetime import timedelta
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.models import Company, Expense, Membership, Product, Sale, Stock
from services.analytics.assistant_engine import answer_question


class RevisionPersonnelleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.co = Company.objects.create(name='Commerce test')
        self.user = User.objects.create_user('PROFIL_TEST')
        Membership.objects.create(user=self.user, company=self.co, role='admin')
        self.client.force_login(self.user)
        self.today = timezone.localdate()

    def test_seuil_et_filtrage(self):
        for i in range(10):
            product = Product.objects.create(company=self.co, sku=str(i), name=f'Au seuil {i}')
            Stock.objects.create(company=self.co, product=product, quantity=2, min_quantity=2)
        Product.objects.create(company=self.co, sku='X', name='Inconnu')
        other = Company.objects.create(name='Autre')
        Product.objects.create(company=other, sku='X', name='Privé')
        self.assertContains(self.client.get(reverse('dashboard')), '10 références au seuil')
        self.assertContains(self.client.get(reverse('diagnostic')), '10 référence(s)')
        low = self.client.get(reverse('stocks'), {'etat':'seuil'}).context
        self.assertEqual(len(low['rows']), 10)
        missing = self.client.get(reverse('stocks'), {'etat':'manquant'})
        self.assertContains(missing, 'Inconnu')
        self.assertNotContains(missing, 'Privé')

    def test_depenses_sans_vente(self):
        Expense.objects.create(company=self.co, date=self.today, amount=500, category='Local', label='Loyer')
        self.assertContains(self.client.get(reverse('diagnostic')), 'Examiner les coûts')

    def test_vente_stock_et_ligne_initiale(self):
        url = reverse('sale_create')
        self.assertContains(self.client.get(url), 'Créez votre premier produit')
        p = Product.objects.create(company=self.co, sku='R', name='Riz', sale_price=350)
        Stock.objects.create(company=self.co, product=p, quantity=5, min_quantity=2)
        page = self.client.get(url)
        self.assertEqual(page.context['items'].total_form_count(), 1)
        self.assertEqual(page.context['catalog'][str(p.pk)]['available'], 5)
        fields={'reference':'V1','date':self.today.isoformat(),'channel':'Boutique',
                'articles-TOTAL_FORMS':'2','articles-INITIAL_FORMS':'0'}
        for i in [0,1]:
            fields.update({f'articles-{i}-product':p.pk, f'articles-{i}-quantity':3, f'articles-{i}-unit_price':350})
        self.assertContains(self.client.post(url, fields), '6 unités demandées, 5 disponibles')
        self.assertFalse(Sale.objects.exists())
        fields['articles-1-DELETE']='on'
        self.assertRedirects(self.client.post(url, fields),reverse('sales_ledger'))
        self.assertEqual(Stock.objects.get(product=p).quantity, 2)

