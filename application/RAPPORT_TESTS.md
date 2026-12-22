# SEN-PERF AI · Pilotage · 16 décembre 2026

## Résultats

Sur une extraction neuve, 271 tests sur 271 ont réussi avec SQLite et les mêmes 271 tests ont réussi avec PostgreSQL 16.2. Les essais ont utilisé Python 3.12, Django 5.1.4 et Linux. Les contrôles Django et la recherche de migrations manquantes ont réussi. La migration depuis la version Agent IA a conservé les 91 ventes et les 10 échanges de la copie de test.

## Scénarios critiques reproduits

| Situation fictive | Résultat contrôlé |
|---|---|
| CA de 1 000 000 F CFA, coût de 400 000 et dépenses de 800 000 | Résultat de −200 000 F CFA, alerte de déficit, score global suspendu sans période comparable, puis plafonné à 49 si calculable |
| CA de 1 000 000 puis 900 000 | Seuil de 10 % inclus dans Alertes, Diagnostic et Recommandations |
| Aucune vente sur la période étudiée | Variation indisponible, aucune alerte de recul de 100 % |
| Vente de 10 articles à 1 000, coût historique de 500 et coût catalogue de 700 | Marge de 5 000 F CFA et canal « En ligne » conservé |
| Coût manquant | Simulation bloquée, puis coût complété sans duplication de la vente |
| Transport de 100 000 et loyer de 700 000 | Une réduction de 10 % du transport donne 10 000 F CFA d’économie, puis 70 000 pour une relance sur le loyer |
| Poste inconnu ou plusieurs postes ambigus | Simulation suspendue |
| Cible de charges de 85 000, référence de 100 000 et réalisation de 88 000 | Objectif atteint à 80 % après la fin de la fenêtre |
| Calendrier sur 90 jours | Interruption en cas de lacune non expliquée, traitement des fermetures déclarées, validation chronologique et affichage des fourchettes si les données le permettent |

Les 14 nouveaux tests sont dans apps/core/test_jury.py. Deux scénarios existants ont été adaptés au contrat modifié. Le classement des produits par rentabilité fournit maintenant les coûts historiques dans le CSV. Le test de bienvenue exige désormais que le code de secours soit absent du message.

## Essais complémentaires

- Chromium a chargé 13 pages aux largeurs 320, 390, 820 et 1 366 pixels, dont les parcours de collecte, de simulation, de diagnostic, de recommandations et de double authentification. Aucun dépassement horizontal du document ni erreur JavaScript non interceptée pendant ce parcours.
- PostgreSQL a traité un jeu de 30 000 ventes avec lignes. Le CA attendu de 30 000 000 F CFA et le résultat de 11 850 000 F CFA ont été vérifiés. Six sessions ont ouvert le tableau de bord et interrogé l’agent en parallèle avec six historiques isolés. Cet essai limité ne prédit pas les performances d’un serveur public.
- Sauvegarde SQLite restaurée en base temporaire avec contrôle d’intégrité et des clés étrangères. Export pg_dump et restauration pg_restore dans une autre base de test, avec vérification du nombre de ventes et de discussions.
- Une inscription fictive a déclenché une seule remise SMTP à un serveur local. Le bon destinataire, l’identifiant et le lien ont été vérifiés dans les textes brut et HTML. Aucun mot de passe ou code de secours dans le message. Activation TOTP, refus de réutilisation et connexion avec un nouveau code testés.
- L’agent en ligne a été testé avec des réponses simulées. Le diagnostic local ne nécessite pas d’accès au fournisseur.

## Limites

Le lanceur Windows n’a pas été exécuté sous Windows. Aucun accès à une boîte réelle, à un compte SMTP externe ou à un compte Anthropic n’a été utilisé. La conformité réglementaire, la calibration du barème et les performances prédictives sur le portefeuille d’une entreprise doivent être validées dans son contexte. Aucun gain commercial réel n’est revendiqué.

Pour reproduire les tests, lancez python manage.py test depuis le dossier application dans un environnement de test isolé, sans identifiants de production.
