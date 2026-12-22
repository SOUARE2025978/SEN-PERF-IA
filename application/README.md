Voir LIRE_MOI.txt dans le dossier parent. Demarrage : double-cliquez sur OUVRIR.cmd dans le dossier parent.


## Mise en production (hors poste local)
1. Copier `.env.example` en `.env`, mettre `DEBUG=False`, définir `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` (voir les variables commentées).
2. `python manage.py migrate` puis `python manage.py collectstatic --noinput` (fichiers servis par WhiteNoise).
3. Lancer avec `gunicorn config.wsgi`. Derrière un proxy de confiance uniquement : `BEHIND_PROXY=True` et `TRUST_X_FORWARDED_FOR=True`.
4. PostgreSQL : `DATABASE_ENGINE=postgresql` et `POSTGRES_PASSWORD` (voir `docker-compose.yml`).
