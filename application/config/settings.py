from pathlib import Path
import os
import sys
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')
# Sûr par défaut : le mode débogage doit être demandé explicitement (.env local : DEBUG=True).
DEBUG = os.getenv('DEBUG', 'False').lower() == 'true'
TESTING = 'test' in sys.argv[1:2]
SECRET_KEY = os.getenv('SECRET_KEY')
if not SECRET_KEY:
    if not DEBUG and not TESTING:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured('SECRET_KEY doit être configurée hors du mode local.')
    import secrets
    private_key = BASE_DIR / '.local_secret'
    if not private_key.exists():
        private_key.write_text(secrets.token_urlsafe(48),encoding='utf-8')
    SECRET_KEY=private_key.read_text(encoding='utf-8').strip()
ALLOWED_HOSTS = [x.strip() for x in os.getenv('ALLOWED_HOSTS','127.0.0.1,localhost').split(',') if x.strip()]

INSTALLED_APPS = [
    'django.contrib.admin','django.contrib.auth','django.contrib.contenttypes','django.contrib.sessions',
    'django.contrib.messages','django.contrib.staticfiles','rest_framework','apps.core',
]
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware','whitenoise.middleware.WhiteNoiseMiddleware','django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware','django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware','apps.core.double_acces.FactorGate','django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
ROOT_URLCONF = 'config.urls'
TEMPLATES = [{
    'BACKEND':'django.template.backends.django.DjangoTemplates',
    'DIRS':[BASE_DIR/'templates'], 'APP_DIRS':True,
    'OPTIONS':{'context_processors':['django.template.context_processors.request','django.contrib.auth.context_processors.auth','django.contrib.messages.context_processors.messages','apps.core.context_processors.active_company']},
}]
WSGI_APPLICATION='config.wsgi.application'
ASGI_APPLICATION='config.asgi.application'

if os.getenv('DATABASE_ENGINE','sqlite') == 'postgresql':
    DATABASES={'default':{'ENGINE':'django.db.backends.postgresql','NAME':os.getenv('POSTGRES_DB','senperf'),'USER':os.getenv('POSTGRES_USER','senperf'),'PASSWORD':os.getenv('POSTGRES_PASSWORD',''),'HOST':os.getenv('POSTGRES_HOST','localhost'),'PORT':os.getenv('POSTGRES_PORT','5432')}}
else:
    DATABASES={'default':{'ENGINE':'django.db.backends.sqlite3','NAME':BASE_DIR/os.getenv('DATABASE_NAME','db.sqlite3')}}

AUTH_PASSWORD_VALIDATORS=[
    {'NAME':'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME':'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME':'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME':'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
LANGUAGE_CODE='fr-fr'
TIME_ZONE='Africa/Dakar'
USE_I18N=True
USE_TZ=True
STATIC_URL='static/'
STATICFILES_DIRS=[BASE_DIR/'static']
STATIC_ROOT=BASE_DIR/'staticfiles'
STORAGES={
    'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},
    'staticfiles':{'BACKEND':'whitenoise.storage.CompressedStaticFilesStorage'},
}
MEDIA_URL='media/'
MEDIA_ROOT=BASE_DIR/'media'
DEFAULT_AUTO_FIELD='django.db.models.BigAutoField'
LOGIN_URL='login'
LOGIN_REDIRECT_URL='dashboard'
LOGOUT_REDIRECT_URL='login'
DATA_UPLOAD_MAX_MEMORY_SIZE=10*1024*1024
FILE_UPLOAD_MAX_MEMORY_SIZE=10*1024*1024
# E-mails. Dès que EMAIL_HOST_USER et EMAIL_HOST_PASSWORD sont renseignés dans .env, les messages partent réellement
# par SMTP (Gmail par défaut), même en développement. Sans identifiants, ils s'affichent seulement dans la console.
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '').strip()
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
_smtp_pret = bool(EMAIL_HOST_USER and EMAIL_HOST_PASSWORD)
EMAIL_BACKEND = os.getenv('EMAIL_BACKEND') or ('django.core.mail.backends.smtp.EmailBackend' if _smtp_pret
                                              else 'django.core.mail.backends.console.EmailBackend')
PASSWORD_RESET_TIMEOUT = 30 * 60
EMAIL_HOST = os.getenv('EMAIL_HOST') or ('smtp.gmail.com' if _smtp_pret else 'localhost')
EMAIL_PORT = int(os.getenv('EMAIL_PORT') or ('587' if _smtp_pret else '25'))
EMAIL_USE_SSL = os.getenv('EMAIL_USE_SSL', 'False').lower() == 'true'
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'False' if EMAIL_USE_SSL or not _smtp_pret else 'True').lower() == 'true'
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL') or (f'SEN-PERF AI <{EMAIL_HOST_USER}>' if EMAIL_HOST_USER else 'webmaster@localhost')

REST_FRAMEWORK={'DEFAULT_PERMISSION_CLASSES':['rest_framework.permissions.IsAuthenticated'],'DEFAULT_AUTHENTICATION_CLASSES':['rest_framework.authentication.SessionAuthentication']}
# En production (DEBUG=False) : cookies sécurisés, HTTPS, en-têtes de sécurité.
# Derrière un proxy TLS (nginx, Caddy…), renseigner BEHIND_PROXY=True ; sinon la redirection HTTPS boucle.
BEHIND_PROXY = os.getenv('BEHIND_PROXY', 'False').lower() == 'true'
# X-Forwarded-For n'est cru que si un proxy de confiance le pose (sinon l'IP du journal serait falsifiable).
TRUST_X_FORWARDED_FOR = os.getenv('TRUST_X_FORWARDED_FOR', str(BEHIND_PROXY)).lower() == 'true'
CSRF_TRUSTED_ORIGINS = [x.strip() for x in os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',') if x.strip()]
if BEHIND_PROXY:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
if not DEBUG and not TESTING:
    SESSION_COOKIE_SECURE=True
    CSRF_COOKIE_SECURE=True
    SECURE_SSL_REDIRECT=os.getenv('SECURE_SSL_REDIRECT', 'True').lower() == 'true'
    SECURE_HSTS_SECONDS=int(os.getenv('SECURE_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS=True
    SECURE_CONTENT_TYPE_NOSNIFF=True
SESSION_COOKIE_AGE=60*60*12
SESSION_COOKIE_SAMESITE='Lax'

# Protection contre les essais de mots de passe (voir apps/core/throttle.py).
LOGIN_MAX_FAILURES=int(os.getenv('LOGIN_MAX_FAILURES','5'))
LOGIN_LOCK_SECONDS=int(os.getenv('LOGIN_LOCK_SECONDS',str(15*60)))

LOGGING={'version':1,'disable_existing_loggers':False,
  'handlers':{'console':{'class':'logging.StreamHandler'}},
  'root':{'handlers':['console'],'level':os.getenv('LOG_LEVEL','WARNING')}}

# Cache court, local : clés composées de l'identifiant d'entreprise dans les services.
CACHES={'default':{'BACKEND':'django.core.cache.backends.locmem.LocMemCache','LOCATION':'senperf-local-v1','TIMEOUT':60},
        # Suivi de progression des importations : partagé entre processus (fichiers), indépendant du cache par défaut.
        'imports':{'BACKEND':'django.core.cache.backends.filebased.FileBasedCache','LOCATION':str(BASE_DIR/'.cache_imports'),'TIMEOUT':6*3600}}
# Importations en arrière-plan (fil d'exécution). Mettre à True pour les exécuter dans la requête (tests, débogage).
IMPORT_SYNC=os.getenv('IMPORT_SYNC','False').lower()=='true'


# SENPERF_METIER_ORM_INSTALLATION
INSTALLED_APPS = list(INSTALLED_APPS) + ["senperf_metier.apps.SenperfMetierConfig"]

PUBLIC_URL=os.getenv('PUBLIC_URL','').strip().rstrip('/')
