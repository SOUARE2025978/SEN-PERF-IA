from django import forms
from django.conf import settings
from django.contrib.auth import views
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.contrib.auth.models import User
from django.db.models import Q
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from .secours import utiliser_code



def compte_recuperable(identifiant,avec_code=False):
    valeur = identifiant.strip()
    comptes = User.objects.filter(is_active=True)
    if not avec_code:
        comptes = comptes.filter(last_login__isnull=False)
    compte = comptes.filter(username=valeur).first()
    if compte is None:
        candidats = comptes.filter(
            Q(email__iexact=valeur) | Q(identifiant_connexion__valeur=valeur.lower())
        ).distinct()[:2]
        comptes_trouves = list(candidats)
        compte = comptes_trouves[0] if len(comptes_trouves) == 1 else None
    return compte if compte and compte.has_usable_password() else None


class DemandeLienForm(PasswordResetForm):
    # PasswordResetForm.save utilise ce champ pour appeler get_users.
    email = forms.CharField(label='Identifiant ou adresse e-mail', max_length=254,
                            widget=forms.TextInput(attrs={'autocomplete': 'username'}))

    def get_users(self, email):
        compte = compte_recuperable(email)
        if compte and compte.email:
            yield compte


class DemandeLienView(views.PasswordResetView):
    form_class = DemandeLienForm
    template_name = 'registration/password_reset_form.html'
    email_template_name = 'registration/password_reset_email.txt'
    subject_template_name = 'registration/password_reset_subject.txt'
    success_url = '/mot-de-passe/email-envoye/'

    def local(self):
        return settings.EMAIL_BACKEND == 'django.core.mail.backends.console.EmailBackend'

    def get_context_data(self, **kwargs):
        return super().get_context_data(recuperation_locale=self.local(), **kwargs)

    @method_decorator(sensitive_post_parameters("code"))
    def post(self, request, *args, **kwargs):
        if self.local() or request.POST.get('code') or request.POST.get('mode')=='code':
            form = self.get_form()
            if form.is_valid():
                compte = compte_recuperable(form.cleaned_data['email'],avec_code=True)
                suite = utiliser_code(compte, request.POST.get('code', '')[:100])
                if suite:
                    return suite
                form.add_error(None, 'Vérifiez votre identifiant et votre code de secours.')
            return self.form_invalid(form)
        return super().post(request, *args, **kwargs)


class NouveauMotDePasseForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['new_password1'].help_text = ''
        self.fields['new_password2'].label = 'Confirmez le nouveau mot de passe'
