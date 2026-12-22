"""TOTP RFC 6238. La clé dépend du secret local et du sel propre à cette activation."""
import base64
import hashlib
import hmac
import secrets
import time

from django.contrib.auth import login, logout, get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from .models import SecondFactor
from .secours import utiliser_code, code_personnel
from . import throttle


def key(uid,salt):
    return salted_hmac('senperf.totp.1',f'{uid}/{salt}',algorithm='sha256').digest()[:20]


def pin(secret,step):
    raw=hmac.new(secret,step.to_bytes(8,'big'),hashlib.sha1).digest()
    i=raw[-1]&15
    return f'{(int.from_bytes(raw[i:i+4],"big")&0x7fffffff)%1000000:06d}'


def validate(uid,salt,value,last=-1):
    step=int(time.time())//30
    for i in (step,step-1,step+1):
        if i>last and hmac.compare_digest(pin(key(uid,salt),i).encode(),value.encode()):
            return i
    return None


def begin(request,user,destination):
    request.session.cycle_key()
    request.session['challenge']=[user.pk,user.get_session_auth_hash(),int(time.time()),destination]
    return redirect('challenge')


@never_cache
@sensitive_post_parameters('otp')
def challenge(request):
    pending=request.session.get('challenge')
    if not pending or time.time()-pending[2]>300:
        request.session.pop('challenge',None)
        return redirect('login')
    uid,digest,_,destination=pending
    user=get_user_model().objects.filter(pk=uid,is_active=True).first()
    if not user or not hmac.compare_digest(digest,user.get_session_auth_hash()):
        return redirect('login')
    error=''
    if request.method=='POST':
        ident=f'totp-{uid}'
        if throttle.is_locked(request,ident):
            request.session.pop('challenge',None)
            return redirect('login')
        value=request.POST.get('otp','').strip()
        with transaction.atomic():
            factor=SecondFactor.objects.select_for_update().filter(user=user).first()
            if not factor:
                return redirect('login')
            step=validate(uid,factor.salt,value,factor.last_step)
            if step is not None:
                ok=SecondFactor.objects.filter(pk=factor.pk,last_step__lt=step).update(last_step=step)
            elif len(value)>10 and utiliser_code(user,value):
                factor.delete()
                destination='double_acces'
                ok=True
            else:
                ok=False
            if ok:
                throttle.reset(request,ident)
                request.session.pop('challenge',None)
                login(request,user,backend='django.contrib.auth.backends.ModelBackend')
                request.session['factor_ok']=factor.salt
                return redirect(destination)
        throttle.register_failure(request,ident)
        error='Code incorrect ou déjà utilisé. Attendez le prochain code.'
    return render(request,'registration/challenge.html',dict(error=error))


@login_required
@never_cache
@sensitive_post_parameters('otp','password')
def settings_factor(request):
    user=request.user
    row=SecondFactor.objects.filter(user=user).first()
    error=''
    setup=request.session.get('enrollment')
    if setup and (setup[0]!=user.pk or time.time()-setup[2]>300):
        request.session.pop('enrollment',None)
        setup=None
    if request.method=='POST':
        ident=f'totp-settings-{user.pk}'
        if throttle.is_locked(request,ident):
            error='Trop de tentatives. Réessayez plus tard.'
        elif not user.check_password(request.POST.get('password','')):
            error='Vérifiez le mot de passe.'
            throttle.register_failure(request,ident)
        elif not row and not setup:
            setup=[user.pk,secrets.token_hex(24),int(time.time())]
            request.session['enrollment']=setup
        else:
            value=request.POST.get('otp','').strip()
            step=validate(user.pk,row.salt if row else setup[1],value,row.last_step if row else -1)
            if step is None:
                error='Code invalide ou déjà utilisé. Vérifiez l’heure de votre téléphone.'
                throttle.register_failure(request,ident)
            else:
                with transaction.atomic():
                    if row:
                        SecondFactor.objects.filter(pk=row.pk,last_step__lt=step).delete()
                        request.session.pop('factor_ok',None)
                    else:
                        row,created=SecondFactor.objects.get_or_create(user=user,defaults=dict(salt=setup[1],last_step=step))
                        if not created:
                            return redirect('double_acces')
                        # Une ancienne clé de secours éventuellement reçue par e-mail ne doit pas servir de deuxième facteur.
                        from .models import SecoursCompte
                        SecoursCompte.objects.filter(user=user).delete()
                        code_personnel(user)
                        request.session['factor_ok']=row.salt
                request.session.pop('enrollment',None)
                throttle.reset(request,ident)
                return redirect('double_acces')
    return render(request,'registration/double_acces.html',dict(enabled=bool(row),error=error,
        secret=base64.b32encode(key(user.pk,setup[1])).decode() if setup and not row else ''))


class FactorGate:
    """Retire les anciennes sessions non vérifiées dès l’activation du second facteur."""
    def __init__(self,get_response):
        self.get_response=get_response

    def __call__(self,request):
        if request.user.is_authenticated:
            salt=SecondFactor.objects.filter(user_id=request.user.pk).values_list('salt',flat=True).first()
            if salt and request.session.get('factor_ok')!=salt:
                logout(request)
                return redirect('login')
        return self.get_response(request)
