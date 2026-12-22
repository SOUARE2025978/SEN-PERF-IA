import re
from time import time

from django import forms
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.core import signing
from django.core.cache import cache
from django.template.loader import render_to_string
from django.core.mail import send_mail
from django.urls import reverse
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils.text import slugify
from django.views.decorators.cache import never_cache

from datetime import timedelta
from django.db.models import F
from django.utils import timezone
from .models import IdentifiantConnexion, ConfirmationEnAttente
from .secours import code_personnel, valeur_code
from .models import SecoursCompte
from django.utils.crypto import salted_hmac, constant_time_compare

SESSION_KEY = 'inscription_en_cours'
SALT_CONTINUER = 'senperf.continuer-inscription'
VALIDITE_LIEN = 24 * 3600


def empreinte_lien(user):
    # Un changement de mot de passe, d’adresse ou une connexion invalide ce lien.
    return salted_hmac('senperf/activation/v2',f'{user.pk}|{user.email}|{user.password}|{user.last_login}',algorithm='sha256').hexdigest()



def disponible(nom):
    from django.db.models.functions import Trim
    return not (User.objects.annotate(key=Trim('username')).filter(key__iexact=nom).exists()
                or IdentifiantConnexion.objects.annotate(key=Trim('valeur')).filter(key__iexact=nom).exists())


def suggestions(profil):
    prenom = slugify(profil['first_name']) or 'membre'
    nom = slugify(profil['last_name']) or 'compte'
    local = slugify(profil['email'].split('@')[0].replace('.', '-'))
    choix = []
    for base in (f'{prenom}.{nom}', f'{prenom[0]}.{nom}', local or prenom):
        base = base[:70].strip('.-')
        candidat = base
        numero = 2
        while candidat in choix or not disponible(candidat):
            candidat = f'{base}{numero}'
            numero += 1
        choix.append(candidat)
    return choix


class ChoixForm(forms.Form):
    identifiant = forms.CharField(max_length=80, label='Votre identifiant',
                                 widget=forms.TextInput(attrs={'autocomplete': 'username'}))

    def clean_identifiant(self):
        nom = self.cleaned_data['identifiant'].lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{1,79}', nom):
            raise forms.ValidationError('Utilisez de 2 à 80 lettres sans accent, chiffres, points, tirets ou tirets bas.')
        if not disponible(nom):
            raise forms.ValidationError('Cet identifiant est déjà pris. Choisissez une autre suggestion.')
        return nom


@never_cache
def choisir_identifiant(request):
    if request.user.is_authenticated:
        return redirect('landing')
    profil = request.session.get(SESSION_KEY)
    if not profil or time() - profil['date'] > 900:
        request.session.pop(SESSION_KEY, None)
        return redirect('register')
    choix = suggestions(profil)
    form = ChoixForm(request.POST if request.method == 'POST' else None, initial={'identifiant': choix[0]})
    if request.method == 'POST' and form.is_valid():
        nom = form.cleaned_data['identifiant']
        try:
            with transaction.atomic():
                user = User.objects.create(username=profil['email'], email=profil['email'],
                                           first_name=profil['first_name'], last_name=profil['last_name'],
                                           password=profil['empreinte'])
                IdentifiantConnexion.objects.create(user=user, valeur=nom)
                code_personnel(user)
                mettre_en_attente(request, user)
        except IntegrityError:
            if User.objects.filter(username=profil['email']).exists():
                request.session.pop(SESSION_KEY, None)
                messages.info(request, 'Un compte existe déjà avec cette adresse. Connectez-vous.')
                return redirect('login')
            if disponible(nom):
                raise
            form.add_error('identifiant', 'Cet identifiant vient d’être pris. Choisissez une autre proposition.')
            choix = suggestions(profil)
        else:
            request.session.pop(SESSION_KEY, None)
            if envoyer_confirmation(request, user):
                messages.success(request, f'Votre compte a été créé. Un e-mail de confirmation a été envoyé à {user.email} : '
                                          'conservez votre identifiant, puis ouvrez « Continuer vers votre entreprise ».')
            # Un échec reste dans la file persistante, sans alerte sur la connexion.
            return redirect('login')
    return render(request, 'registration/identifiant.html', {'form': form, 'choix': choix})


def mettre_en_attente(request, user):
    origine = (getattr(settings,'PUBLIC_URL','') or request.build_absolute_uri('/')).rstrip('/')
    message, _ = ConfirmationEnAttente.objects.get_or_create(
        user=user, defaults={'destinataire': user.email, 'origine': origine, 'prochain_essai': timezone.now()})
    if message.origine!=origine and message.destinataire.casefold()==user.email.casefold():
        message.origine=origine
        message.save(update_fields=['origine'])
    return message


def envoyer_confirmation(request, user):
    message = mettre_en_attente(request, user)
    return expedier(message.pk, immediat=True)


def expedier(pk, immediat=False):
    """Réserve la tentative avant d’ouvrir la connexion SMTP."""
    maintenant = timezone.now()
    envois = ConfirmationEnAttente.objects.filter(pk=pk)
    message = envois.select_related('user').first()
    if message is None:
        return True
    if not message.user.is_active or message.user.email.casefold() != message.destinataire.casefold():
        envois.delete()
        return False
    if not immediat and message.prochain_essai > maintenant:
        return False
    # Le bail empêche le bouton de renvoi et le traitement Windows de doubler le même envoi.
    reservation = maintenant + timedelta(minutes=2)
    disponibles = envois.filter(prochain_essai=message.prochain_essai, bail__isnull=True) | envois.filter(
        prochain_essai=message.prochain_essai, bail__lte=maintenant)
    if not disponibles.update(bail=reservation, tentatives=F('tentatives')+1):
        return False
    reserve = envois.filter(bail=reservation)
    accepte = False
    try:
        if not settings.EMAIL_BACKEND.endswith(('console.EmailBackend', 'dummy.EmailBackend', 'filebased.EmailBackend')):
            user = message.user
            jeton = signing.dumps({'user':user.pk,'signature':empreinte_lien(user)},salt=SALT_CONTINUER)
            identite = getattr(user, 'identifiant_connexion', None)
            contexte = {'prenom':user.first_name, 'nom':user.last_name,
                        'identifiant':identite.valeur if identite else user.username,
                        'lien':message.origine + reverse('continuer_inscription', args=[jeton]),
                        'validite':VALIDITE_LIEN // 3600}
            accepte = send_mail('Votre compte SEN-PERF AI a été créé', render_to_string('emails/confirmation_compte.txt', contexte),
                                None, [message.destinataire], html_message=render_to_string('emails/confirmation_compte.html', contexte),
                                fail_silently=False) == 1
    except Exception:
        logging.getLogger(__name__).exception('Échec de remise SMTP de la confirmation')
    if accepte:
        reserve.delete()
    else:
        delai = min(2 ** min(message.tentatives, 5), 30)
        reserve.update(bail=None, prochain_essai=maintenant + timedelta(minutes=delai))
    return accepte


def traiter_confirmations():
    maintenant = timezone.now()
    messages = ConfirmationEnAttente.objects.filter(prochain_essai__lte=maintenant)
    disponibles = messages.filter(bail__isnull=True) | messages.filter(bail__lte=maintenant)
    for pk in list(disponibles.order_by('prochain_essai').values_list('pk', flat=True)[:25]):
        expedier(pk)


def renvoyer_confirmation(request):
    """Renvoi du message de confirmation. Réponse identique que le compte existe ou non (pas de fuite d'information)."""
    if request.method == 'POST':
        email = (request.POST.get('email') or '').strip().lower()[:254]
        cle = f'senperf:renvoi:{email}'
        compteur = cache.get(cle, 0)
        if compteur >= 3:
            messages.error(request, 'Trop de demandes pour cette adresse. Réessayez dans une heure.')
            return redirect('renvoyer_confirmation')
        cache.set(cle, compteur + 1, 3600)
        user = User.objects.filter(email__iexact=email, is_active=True).first() if email else None
        envoye = envoyer_confirmation(request, user) if user else True
        if envoye:
            messages.success(request, 'Si un compte correspond à cette adresse, l’e-mail de confirmation vient d’être renvoyé.')
        else:
            messages.error(request, 'L’e-mail n’a pas pu être envoyé pour le moment. Réessayez dans quelques minutes.')
        return redirect('login' if envoye else 'renvoyer_confirmation')
    return render(request, 'registration/renvoyer_confirmation.html')


@never_cache
def continuer_inscription(request, token):
    """Lien reçu par e-mail : connecte le titulaire du compte et ouvre « Configurer votre entreprise »."""
    try:
        info = signing.loads(token, salt=SALT_CONTINUER, max_age=VALIDITE_LIEN)
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=info['user'],is_active=True)
            if not constant_time_compare(info['signature'],empreinte_lien(user)):
                raise signing.BadSignature
            from .models import SecondFactor
            if SecondFactor.objects.filter(user=user).exists():
                return redirect('login')
            login(request,user,backend='django.contrib.auth.backends.ModelBackend')
    except (signing.BadSignature, User.DoesNotExist, KeyError):
        messages.error(request, 'Ce lien n’est plus valable. Connectez-vous pour continuer vers votre entreprise.')
        return redirect('login')
    from .utils import get_active_membership
    return redirect('dashboard' if get_active_membership(request) else 'company_setup')
