import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from .management.commands.configurer_email import ecrire_env


class EcritureEnvTests(SimpleTestCase):
    def test_met_a_jour_sans_toucher_aux_autres_lignes(self):
        with tempfile.TemporaryDirectory() as dossier:
            env = Path(dossier) / '.env'
            env.write_text('DEBUG=True\nEMAIL_HOST_USER=ancien@x.sn\nSECRET_KEY=abc\n', encoding='utf-8')
            ecrire_env(env, {'EMAIL_HOST_USER': 'nouveau@gmail.com', 'EMAIL_HOST_PASSWORD': 'abcdefghijklmnop'})
            lignes = env.read_text(encoding='utf-8').splitlines()
        self.assertIn('DEBUG=True', lignes)
        self.assertIn('SECRET_KEY=abc', lignes)
        self.assertIn('EMAIL_HOST_USER=nouveau@gmail.com', lignes)
        self.assertNotIn('EMAIL_HOST_USER=ancien@x.sn', lignes)

    def test_cree_le_fichier_depuis_l_exemple(self):
        with tempfile.TemporaryDirectory() as dossier:
            (Path(dossier) / '.env.example').write_text('DEBUG=True\n', encoding='utf-8')
            env = Path(dossier) / '.env'
            ecrire_env(env, {'EMAIL_HOST_USER': 'a@gmail.com', 'EMAIL_HOST_PASSWORD': 'x'})
            self.assertIn('EMAIL_HOST_PASSWORD=x', env.read_text(encoding='utf-8'))
