"""Limitation des échecs de connexion (clé : IP + identifiant), sans dépendance externe."""
from django.conf import settings
from django.core.cache import cache


def client_ip(request):
    """IP du client. X-Forwarded-For n'est utilisé que derrière un proxy de confiance déclaré."""
    if getattr(settings, 'TRUST_X_FORWARDED_FOR', False):
        forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
        if forwarded:
            return forwarded.split(',')[-1].strip() or None
    return request.META.get('REMOTE_ADDR') or None


def _key(request, username):
    return 'senperf:login-fail:%s:%s' % (client_ip(request) or '-', (username or '').strip().lower()[:150])


def is_locked(request, username):
    return cache.get(_key(request, username), 0) >= settings.LOGIN_MAX_FAILURES


def register_failure(request, username):
    key = _key(request, username)
    try:
        cache.add(key, 0, settings.LOGIN_LOCK_SECONDS)
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, settings.LOGIN_LOCK_SECONDS)
        return 1


def reset(request, username):
    cache.delete(_key(request, username))
