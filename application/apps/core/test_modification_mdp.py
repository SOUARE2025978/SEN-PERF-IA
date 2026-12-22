from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class ModificationMotDePasseTests(TestCase):
    def setUp(self):
        self.ancien = 'Ancien!9842-Compte'
        self.user = User.objects.create_user('aminata.diallo', password=self.ancien)
        self.client.force_login(self.user)
        self.url = reverse('password_change')

    def envoyer(self, nouveau, confirmation=None, actuel=None):
        return self.client.post(self.url, {
            'old_password': actuel or self.ancien,
            'new_password1': nouveau,
            'new_password2': nouveau if confirmation is None else confirmation,
        })

    def test_formulaire_initial(self):
        page = self.client.get(self.url)
        self.assertContains(page, 'type="password"', count=3)
        self.assertNotContains(page, 'id_new_password1-erreurs')
        self.assertNotContains(page, '8 caractères')
        self.assertNotContains(page, 'helptext')

    def test_erreurs_des_validateurs(self):
        for mot, code in [('ab!', 'password_too_short'), ('123456789123456', 'password_entirely_numeric'),
                          ('password', 'password_too_common'), (self.user.username, 'password_too_similar')]:
            with self.subTest(code=code):
                page = self.envoyer(mot)
                self.assertTrue(page.context['form'].has_error('new_password1', code))
                self.assertContains(page, 'aria-describedby="id_new_password1-erreurs"')
                self.assertNotContains(page, 'id_new_password2-erreurs')

    def test_champs_independants(self):
        page = self.envoyer('Nouveau!9842-Fleuve', 'autre', 'incorrect')
        self.assertContains(page, 'id_old_password-erreurs')
        self.assertContains(page, 'id_new_password2-erreurs')
        self.assertNotContains(page, 'id_new_password1-erreurs')

    def test_modification_valide(self):
        mot = 'Nouveau!9842-Fleuve'
        self.assertRedirects(self.envoyer(mot), reverse('mon_profil'), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(mot))
        self.assertFalse(self.user.check_password(self.ancien))
        self.assertEqual(self.client.get(self.url).status_code, 200)
