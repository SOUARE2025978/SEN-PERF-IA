# Vérifications effectuées — 28 novembre 2026

## Résultats

- `python manage.py check` : aucune erreur.
- `python manage.py makemigrations --check --dry-run` : aucun changement de schéma non migré.
- `python manage.py test --noinput` : **159 tests réussis** (dont 36 tests de non-régression des révisions du 28 au 30 novembre), exécutés sur une base isolée avec les dépendances épinglées du projet.
- `node --check` : scripts app.js et operations.js valides.
- Pages du parcours principal : réponses HTTP 200 sur les tests d’intégration.
- Exports PDF, PNG, XLSX, CSV, JSON et HTML : réponse HTTP 200 sur des données contenant des ventes du mois précédent.
- Données synthétiques supplémentaires : affichage serveur du tableau de bord, diagnostic, ventes, finances et maturité ; syntaxe des scripts intégrés vérifiée ; demande de prévision sur un historique quotidien de 70 jours : réponse HTTP 200.
- Base livrée : contrôle d’intégrité SQLite réussi ; empreinte identique à la base de l’archive source.

## Scénarios couverts

Vente et totaux décimaux ; sortie de stock ; refus sans stock suffisant ; répétition d’un produit ; refus d’une référence déjà enregistrée ; produit ou client d’une autre entreprise ; refus des écritures employé ; CSRF ; journal isolé ; création de produit ; refus des prix négatifs ; formulaire de vente ; dépenses ; objectif d’une autre entreprise ; questionnaire de maturité ; segmentation excluant les ventes en attente et futures ; réponse de l’assistant sur sept jours ; comparaison float/Decimal ; export sans score inventé ; ventes futures refusées ; dates d’objectifs invalides ; échappement des balises dans les graphiques ; refus d’une prévision à partir de données anciennes. Les tests antérieurs couvrent notamment les formats d’import et le moteur d’assistant.

## Environnement des tests finaux

Python 3.12, Linux, SQLite en mémoire pour la suite de tests. Versions :

Django 5.1.4 ; djangorestframework 3.15.2 ; numpy 2.3.5 ; pandas 2.2.3 ; scikit-learn 1.8.0 ; reportlab 4.4.9 ; Pillow 13.0.0 ; plotly 5.24.1

## Vérifications restant à faire sur le poste cible

- Les scripts Windows PowerShell 5.1 sont fournis mais n’ont pas été exécutés sous Windows dans cet environnement.
- La tentative d’ouverture automatisée de Chromium a échoué à cause d’une restriction du système. Le rendu visuel réel, les clics, les graphiques et les dimensions mobiles restent donc à valider dans un navigateur sur le poste cible ; le contrôle HTTP ne les remplace pas.
- Aucun envoi réel n8n/email, test PostgreSQL, test de charge ou audit complet de cybersécurité n’a été réalisé.
- Les tests de vente vérifient les contrôles et retours arrière transactionnels. Ils ne constituent pas un essai de charge concurrente sur plusieurs postes ; SQLite reste destiné à l’utilisation locale.
- Aucune preuve de précision prédictive sur les données réelles de l’entreprise n’est revendiquée.

## Empreinte de la base source conservée

SHA-256 de db.sqlite3 : `5e944fdd9705872ae014f574d999b9f3468b569cf94b23237557b37c27834db7`.

## Sortie de la suite de tests finale

```text
Found 52 test(s).
System check identified no issues (0 silenced).
Creating test database for alias 'default'...
....................................................
----------------------------------------------------------------------
Ran 52 tests in 6.176s

OK
Destroying test database for alias 'default'...
```


## Révision du 28 novembre 2026
- Parcours rejoué dans un navigateur (ordinateur 1440 px et mobile 390 px) sur 31 pages : aucune erreur JavaScript, aucun défilement horizontal de page, un seul titre principal par page.
- La base `db.sqlite3` n’est pas livrée : elle est créée au premier démarrage (`migrate`).
- Limites : pas de test de charge, pas de test PostgreSQL réel, vérification de l’e-mail à l’inscription non implémentée.
