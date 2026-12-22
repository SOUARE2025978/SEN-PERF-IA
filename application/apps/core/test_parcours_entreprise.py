from pathlib import Path

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Company, Membership


class ParcoursEntrepriseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('nouveau', password='MotDePasse-Solide-42')
        self.client.force_login(self.user)

    def test_page_de_configuration_epuree(self):
        page = self.client.get(reverse('company_setup'))
        self.assertContains(page, 'Configurer votre entreprise')
        self.assertNotContains(page, 'Étape 1')
        self.assertNotContains(page, 'Statut social')
        self.assertContains(page, 'Statut juridique')

    def test_creation_redirige_vers_le_tableau_de_bord_avec_message(self):
        r = self.client.post(reverse('company_setup'), {
            'name': 'Boutique Teranga', 'sector': 'Commerce alimentaire (boutique, épicerie)', 'size': 'SARL', 'location': 'Dakar',
            'currency': 'XOF', 'sales_drop_threshold': 10, 'stock_alert_threshold': 10})
        self.assertRedirects(r, reverse('dashboard'))
        page = self.client.get(reverse('dashboard'))
        self.assertTrue(Membership.objects.filter(user=self.user, company__name='Boutique Teranga').exists())
        self.assertContains(page, 'Commencez par vos données')
        self.assertContains(page, reverse('imports'))

    def test_message_de_creation_affiche_une_fois(self):
        r = self.client.post(reverse('company_setup'), {
            'name': 'Boutique Teranga', 'sector': 'Commerce alimentaire (boutique, épicerie)', 'size': 'SARL', 'location': 'Dakar',
            'currency': 'XOF', 'sales_drop_threshold': 10, 'stock_alert_threshold': 10}, follow=True)
        self.assertContains(r, 'Votre entreprise a été créée avec succès.')
        self.assertContains(r, 'flash temporaire success')
        self.assertNotContains(self.client.get(reverse('dashboard')), 'Votre entreprise a été créée avec succès.')

    def test_tableau_de_bord_allege(self):
        co = Company.objects.create(name='Allégée')
        Membership.objects.create(user=self.user, company=co, role='admin')
        page = self.client.get(reverse('dashboard'))
        for absent in ('Vos priorités', 'Recommandations</h2>', 'Dernières ventes</h2>', 'Vos catégories de ventes', 'Prévision des ventes</h2>'):
            self.assertNotContains(page, absent)
        for present in ('Dernières ventes', 'Catégories de ventes', 'Prévisions des ventes', 'Explorer les ventes', 'Comprendre le calcul'):
            self.assertContains(page, present)

    def test_renommages(self):
        co = Company.objects.create(name='Renommages')
        Membership.objects.create(user=self.user, company=co, role='admin')
        attendu = {'finance': 'Données financières', 'assistant': 'Assistant automatique', 'sales': 'Analyse des ventes',
                   'scores': 'Score de performance', 'anomalies': 'Détection d’anomalies', 'simulator': 'Simulation',
                   'imports': 'Données à importer', 'diagnostic': 'Diagnostic de votre entreprise'}
        for nom, titre in attendu.items():
            self.assertContains(self.client.get(reverse(nom)), f'<h1', msg_prefix=nom)
            self.assertContains(self.client.get(reverse(nom)), titre, msg_prefix=nom)
        for nom, ancien in {'diagnostic': 'Observer', 'ledger' if False else 'sales_ledger': 'Traçabilité commerciale',
                            'stocks': 'class="eyebrow">Inventaire', 'sales': 'Analyse commerciale', 'scores': 'Méthode transparente',
                            'maturity': 'Diagnostic des pratiques', 'anomalies': 'Détection statistique',
                            'recommendations': 'Actions explicables', 'simulator': 'Et si', 'objectives': 'Passer du constat',
                            'alerts': 'Alerte + explication', 'company_settings': 'class="eyebrow">Configuration'}.items():
            self.assertNotContains(self.client.get(reverse(nom)), ancien, msg_prefix=nom)


class VideoBanniereTests(TestCase):
    CHEMIN = Path(__file__).resolve().parent.parent.parent / 'static' / 'video' / 'banniere-ca.mp4'

    def setUp(self):
        self.user = User.objects.create_user('video', password='MotDePasse-Solide-42')
        co = Company.objects.create(name='Vidéo SARL')
        Membership.objects.create(user=self.user, company=co, role='admin')
        self.client.force_login(self.user)
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.CHEMIN=Path(folder.name)/'banniere-ca.mp4'
        mock=patch('django.contrib.staticfiles.finders.find',side_effect=lambda path: str(self.CHEMIN) if self.CHEMIN.exists() and str(path).endswith('.mp4') else None)
        mock.start()
        self.addCleanup(mock.stop)

    def test_sans_fichier_pas_de_balise_video(self):
        for nom in ('dashboard', 'diagnostic'):
            self.assertNotContains(self.client.get(reverse(nom)), 'data-video-fond')

    def test_avec_fichier_video_silencieuse_en_boucle_et_image_de_remplacement(self):
        self.CHEMIN.write_bytes(b'\x00\x00\x00\x18ftypmp42')
        for nom in ('dashboard', 'diagnostic'):
            page = self.client.get(reverse(nom))
            for attendu in ('data-video-fond', 'autoplay', 'muted', 'loop', 'playsinline', 'poster=', 'image.webp', 'banniere-ca.mp4'):
                self.assertContains(page, attendu, msg_prefix=nom)
