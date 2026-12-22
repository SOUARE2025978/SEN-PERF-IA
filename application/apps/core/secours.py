import secrets
import uuid

from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django.shortcuts import redirect, render
from django.utils.crypto import salted_hmac
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from .models import SecoursCompte


def valeur_code(compte, secours):
    signature = salted_hmac('sen-perf/secours/v1', f'{compte.pk}/{secours.nonce}/{compte.password}',
                            algorithm='sha256').hexdigest()[:24].upper()
    return '-'.join(signature[i:i + 4] for i in range(0, 24, 4))


def code_personnel(compte):
    secours, _ = SecoursCompte.objects.get_or_create(user=compte, defaults={'nonce': uuid.uuid4()})
    return valeur_code(compte, secours)


def utiliser_code(compte, saisie):
    if not compte:
        return
    secours = SecoursCompte.objects.filter(user=compte).first()
    if secours is None:
        return
    normalise = ''.join(saisie.upper().split()).replace('-', '')
    attendu = valeur_code(compte, secours).replace('-', '')
    if not secrets.compare_digest(normalise.encode(), attendu.encode()):
        return
    nombre, _ = SecoursCompte.objects.filter(pk=secours.pk, nonce=secours.nonce).delete()
    if nombre:
        return redirect('password_reset_confirm', uidb64=urlsafe_base64_encode(str(compte.pk).encode()),
                        token=default_token_generator.make_token(compte))


@login_required
@never_cache
@sensitive_post_parameters('password')
def mon_code(request):
    contexte = {}
    if request.method == 'POST':
        if request.user.check_password(request.POST.get('password', '')):
            contexte['code_secours'] = code_personnel(request.user)
        else:
            contexte['erreur'] = 'Vérifiez votre mot de passe.'
    return render(request, 'registration/mon_code.html', contexte)
