"""Assistant de configuration de l'envoi d'e-mails : python manage.py configurer_email"""
import getpass
import smtplib
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.core.management.base import BaseCommand, CommandError

CLES = ('EMAIL_HOST','EMAIL_PORT','EMAIL_USE_TLS','EMAIL_USE_SSL','EMAIL_HOST_USER', 'EMAIL_HOST_PASSWORD', 'EMAIL_BACKEND', 'DEFAULT_FROM_EMAIL')


def ecrire_env(chemin, valeurs):
    """Met à jour (ou crée) le fichier .env sans toucher aux autres lignes."""
    chemin = Path(chemin)
    exemple = chemin.with_name('.env.example')
    if chemin.exists():
        lignes = chemin.read_text(encoding='utf-8').splitlines()
    elif exemple.exists():
        lignes = exemple.read_text(encoding='utf-8').splitlines()
    else:
        lignes = ['DEBUG=True']
    garde = [l for l in lignes if l.split('=', 1)[0].strip() not in CLES]
    garde += [f'{cle}={valeur}' for cle, valeur in valeurs.items()]
    chemin.write_text('\n'.join(garde) + '\n', encoding='utf-8')


class Command(BaseCommand):
    help = 'Configure Gmail ou Brevo et teste la remise SMTP sécurisée.'

    def handle(self, *args, **options):
        from django.core.validators import validate_email
        from django.core.exceptions import ValidationError
        self.stdout.write('1. Gmail    2. Brevo SMTP')
        choice=input('Service [1] : ').strip() or '1'
        if choice not in ('1','2'):
            raise CommandError('Choisissez 1 ou 2.')
        gmail=choice=='1'
        host='smtp.gmail.com' if gmail else 'smtp-relay.brevo.com'
        sender=input('Adresse Gmail expéditrice : ' if gmail else 'Adresse expéditrice vérifiée dans Brevo : ').strip()
        try:
            validate_email(sender)
        except ValidationError:
            raise CommandError('Adresse expéditrice invalide.')
        if gmail:
            self.stdout.write('Utilisez le mot de passe d’application Google à 16 caractères après activation de la validation en deux étapes.')
            username=sender
            password=getpass.getpass('Mot de passe d’application Gmail (masqué) : ').replace(' ','')
        else:
            username=input('Identifiant SMTP Brevo : ').strip()
            password=getpass.getpass('Clé SMTP Brevo (masquée) : ').strip()
        if not username or not password or any(c in v for v in (sender,username,password) for c in ('\n','\r')):
            raise CommandError('Identifiants SMTP invalides.')
        self.stdout.write(f'Envoi d’un test à {sender}…')
        try:
            connection=get_connection('django.core.mail.backends.smtp.EmailBackend',host=host,port=587,
                username=username,password=password,use_tls=True,use_ssl=False,timeout=20)
            accepted=EmailMessage('Test SEN-PERF AI','Votre serveur de messagerie a accepté la connexion de SEN-PERF AI. Vérifiez l’arrivée de ce test.',
                                  f'SEN-PERF AI <{sender}>',[sender],connection=connection).send()
        except smtplib.SMTPAuthenticationError:
            raise CommandError('Authentification refusée. Vérifiez le compte et le secret SMTP du service choisi.')
        except smtplib.SMTPException:
            raise CommandError('Échec de la remise SMTP. Vérifiez l’expéditeur autorisé et les paramètres du fournisseur.')
        except OSError:
            raise CommandError('Connexion impossible. Vérifiez Internet et l’accès au port 587.')
        if accepted!=1:
            raise CommandError('Envoi refusé. La configuration précédente est conservée.')
        ecrire_env(Path(settings.BASE_DIR)/'.env',{'EMAIL_HOST':host,'EMAIL_PORT':'587','EMAIL_USE_TLS':'True',
            'EMAIL_USE_SSL':'False','EMAIL_BACKEND':'django.core.mail.backends.smtp.EmailBackend',
            'EMAIL_HOST_USER':username,'EMAIL_HOST_PASSWORD':password,'DEFAULT_FROM_EMAIL':f'SEN-PERF AI <{sender}>'})
        self.stdout.write(self.style.SUCCESS('Test accepté par le serveur. Vérifiez la boîte de réception et les indésirables, puis relancez OUVRIR.cmd.'))
