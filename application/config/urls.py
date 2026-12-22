from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from apps.core import views, inscription
from apps.core import double_acces
from apps.core.connexion import ConnexionView
from apps.core.forms import ConnexionForm, ModificationMotDePasseForm
from apps.core.recuperation import DemandeLienView, NouveauMotDePasseForm

from apps.core.secours import mon_code

from django.contrib.messages.views import SuccessMessageMixin
from django.contrib.auth.decorators import login_required
from django.views.generic import TemplateView


class ModificationConfirmee(SuccessMessageMixin, auth_views.PasswordChangeView):
    success_message = 'Votre mot de passe a été modifié avec succès.'


urlpatterns = [
    path('connexion/verification/',double_acces.challenge,name='challenge'),
    path('compte/double-authentification/',double_acces.settings_factor,name='double_acces'),
    path('compte/profil/', login_required(TemplateView.as_view(template_name='registration/profil.html')), name='mon_profil'),
    path('compte/code-de-secours/', mon_code, name='mon_code'),
    path('inscription/identifiant/', inscription.choisir_identifiant, name='choisir_identifiant'),
    path('inscription/renvoyer/', inscription.renvoyer_confirmation, name='renvoyer_confirmation'),
    path('inscription/continuer/<str:token>/', inscription.continuer_inscription, name='continuer_inscription'),
    path('admin/', admin.site.urls),
    path('', views.landing, name='landing'),
    path('connexion/', ConnexionView.as_view(), name='login'),
    path('deconnexion/', auth_views.LogoutView.as_view(), name='logout'),
    path('mot-de-passe/', ModificationConfirmee.as_view(form_class=ModificationMotDePasseForm, template_name='registration/password_change.html', success_url='/compte/profil/'), name='password_change'),
    path('mot-de-passe/oublie/', DemandeLienView.as_view(), name='password_reset'),
    path('mot-de-passe/email-envoye/', auth_views.PasswordResetDoneView.as_view(template_name='registration/password_reset_done.html'), name='password_reset_done'),
    path('mot-de-passe/reinitialiser/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(template_name='registration/password_reset_confirm.html',form_class=NouveauMotDePasseForm, success_url='/mot-de-passe/modifie/'), name='password_reset_confirm'),
    path('mot-de-passe/modifie/', auth_views.PasswordResetCompleteView.as_view(template_name='registration/password_reset_complete.html'), name='password_reset_complete'),
    path('', include('apps.core.urls')),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)


handler403 = 'apps.core.erreurs.erreur_403'
handler404 = 'apps.core.erreurs.erreur_404'
handler500 = 'apps.core.erreurs.erreur_500'
