import re
from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.urls import reverse


class AccueilEtInscriptionTests(TestCase):
    def test_accueil_redirige_vers_la_connexion(self):
        resp = self.client.get('/')
        self.assertRedirects(resp, reverse('login'), fetch_redirect_response=False)

    def test_deconnexion_renvoie_vers_la_connexion(self):
        user = User.objects.create_user('lecteur', password='Essai-Prive!845a')
        self.client.force_login(user)
        resp = self.client.post(reverse('logout'))
        self.assertRedirects(resp, reverse('login'), fetch_redirect_response=False)

    def test_page_inscription_sans_nom_utilisateur_ni_regles_visibles(self):
        resp = self.client.get(reverse('register'))
        self.assertContains(resp, 'Création de compte')
        for absent in ('Créer un compte', 'Commencez par votre compte administrateur', 'id_username',
                       'Nom d’utilisateur', 'au moins 8 caractères.</li>', 'trop semblable', 'entièrement numérique'):
            self.assertNotContains(resp, absent)
        # Les règles sont dans la page mais masquées tant qu'aucune n'est enfreinte.
        self.assertContains(resp, 'id="pw-rules"')
        self.assertContains(resp, 'hidden')

    def test_inscription_cree_un_compte_identifie_par_email(self):
        resp = self.client.post(reverse('register'), {
            'first_name': 'Awa', 'last_name': 'Ndiaye', 'email': 'Awa.Ndiaye@Exemple.sn',
            'password1': 'Pilotage-Dakar#2026', 'password2': 'Pilotage-Dakar#2026'})
        self.assertRedirects(resp, reverse('choisir_identifiant'))
        User.objects.create_user('awa.ndiaye')
        propositions = self.client.get(reverse('choisir_identifiant')).context['choix']
        self.assertEqual(len(set(propositions)), 3)
        self.assertNotIn('awa.ndiaye', propositions)
        refuse = self.client.post(reverse('choisir_identifiant'), {'identifiant':'awa.ndiaye'})
        self.assertContains(refuse, 'déjà pris')
        self.assertFalse(User.objects.filter(email='awa.ndiaye@exemple.sn').exists())
        self.assertRedirects(self.client.post(reverse('choisir_identifiant'),
                             {'identifiant':propositions[0]}), reverse('login'))
        user = User.objects.get(email='awa.ndiaye@exemple.sn')
        self.assertEqual(user.username, 'awa.ndiaye@exemple.sn')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ['awa.ndiaye@exemple.sn'])
        self.assertIn('Votre compte a été créé', message.body)
        self.assertIn('Continuer vers votre entreprise', message.alternatives[0][0])
        lien = re.search(r'http://testserver/inscription/continuer/\S+', message.body).group(0)
        self.assertRedirects(self.client.get(lien), reverse('company_setup'), fetch_redirect_response=False)
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))

    def test_lien_invalide_renvoie_vers_la_connexion(self):
        self.assertRedirects(self.client.get(reverse('continuer_inscription', args=['jeton-invalide'])), reverse('login'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_regle_enfreinte_affiche_l_erreur_apres_envoi(self):
        resp = self.client.post(reverse('register'), {
            'first_name': 'Awa', 'last_name': 'Ndiaye', 'email': 'awa@exemple.sn',
            'password1': '123', 'password2': '123'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'trop court')
        self.assertFalse(User.objects.filter(email='awa@exemple.sn').exists())

    def test_email_deja_utilise_refuse(self):
        User.objects.create_user('awa@exemple.sn', email='awa@exemple.sn', password='Essai-Prive!845a')
        resp = self.client.post(reverse('register'), {
            'first_name': 'Awa', 'last_name': 'Ndiaye', 'email': 'AWA@exemple.sn',
            'password1': 'Pilotage-Dakar#2026', 'password2': 'Pilotage-Dakar#2026'})
        self.assertContains(resp, 'Un compte existe déjà')


class EmailConfirmationTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.user = User.objects.create_user('awa.fall', email='awa@exemple.sn', password='MotDePasse-Solide-42',
                                            first_name='Awa', last_name='Fall')

    def test_contenu_du_message(self):
        from .inscription import envoyer_confirmation
        from django.test import RequestFactory
        self.assertTrue(envoyer_confirmation(RequestFactory().get('/'), self.user))
        m = mail.outbox[0]
        html = m.alternatives[0][0]
        for attendu in ('SEN-PERF', 'Awa Fall', 'awa.fall', 'Votre compte a été créé', 'Continuer vers votre entreprise'):
            self.assertIn(attendu, html)
        self.assertNotIn('MotDePasse', m.body + html)

    def test_renvoi_et_limitation(self):
        for _ in range(3):
            self.client.post(reverse('renvoyer_confirmation'), {'email': 'awa@exemple.sn'})
        self.assertEqual(len(mail.outbox), 3)
        self.client.post(reverse('renvoyer_confirmation'), {'email': 'awa@exemple.sn'})
        self.assertEqual(len(mail.outbox), 3)

    def test_adresse_inconnue_ne_revele_rien(self):
        r = self.client.post(reverse('renvoyer_confirmation'), {'email': 'inconnu@exemple.sn'}, follow=True)
        self.assertContains(r, 'Si un compte correspond')
        self.assertEqual(len(mail.outbox), 0)

    def test_echec_d_envoi_n_est_pas_presente_comme_un_succes(self):
        from unittest import mock
        with mock.patch('apps.core.inscription.send_mail', side_effect=OSError('SMTP down')):
            r = self.client.post(reverse('renvoyer_confirmation'), {'email': 'awa@exemple.sn'}, follow=True)
        self.assertContains(r, 'n’a pas pu être envoyé')
        self.assertNotContains(r, 'vient d’être renvoyé')
