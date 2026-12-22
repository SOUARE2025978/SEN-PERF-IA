"""Connexion avec verrou temporaire après plusieurs échecs."""
from django.contrib import messages
from django.contrib.auth import views as auth_views

from . import throttle
from .forms import ConnexionForm


class ConnexionView(auth_views.LoginView):
    template_name = 'registration/login.html'
    authentication_form = ConnexionForm

    def post(self, request, *args, **kwargs):
        identifiant = request.POST.get('username', '')
        if throttle.is_locked(request, identifiant):
            messages.error(request, 'Trop de tentatives. Patientez quelques minutes avant de réessayer.')
            response = self.render_to_response(self.get_context_data(form=self.get_form_class()(request)))
            response.status_code = 429
            return response
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        throttle.reset(self.request, self.request.POST.get('username', ''))
        from .double_acces import begin,SecondFactor
        if SecondFactor.objects.filter(user=form.get_user()).exists():
            return begin(self.request,form.get_user(),self.get_success_url())
        return super().form_valid(form)

    def form_invalid(self, form):
        identifiant = self.request.POST.get('username', '')
        throttle.register_failure(self.request, identifiant)
        return super().form_invalid(form)
