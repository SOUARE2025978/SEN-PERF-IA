# Menu profil, connexion et imports — 30 novembre 2026

- **Menu du profil (barre supérieure)** : carte d'identité (initiales, nom complet, rôle en pastille, e-mail), actions avec icônes, séparateurs, « Déconnexion » en rouge. « Modifier votre mot de passe » tient sur une seule ligne. Il se ferme au clic extérieur et à Échap, et s'adapte aux petits écrans.
- **Page de connexion** : le titre « Connexion » et sa phrase d'accroche sont centrés dans leur bloc (vérifié à 1440 px et 375 px).
- **Imports — l'application tient désormais compte de toutes les données** :
  - nouveaux types : **État des stocks** (une ligne par produit et par agence, additionnée par produit ; remplace le stock précédent ; mouvement d'ajustement tracé), **Dépenses** (date, nature, libellé, montant ; sans doublon au ré-import) et **Clients des ventes** (rattache un client à des ventes déjà importées : clients actifs, segments, meilleurs clients) ;
  - après chaque import, le tableau de bord, les recommandations et les anomalies de dépenses sont recalculés automatiquement ;
  - le tableau de bord propose aussi 180 et 365 jours : des données de 2024-2026 n'apparaissaient pas avec les seules fenêtres de 7, 30 et 90 jours ;
  - bilans d'import détaillés par type, liens vers les pages concernées, modèles de fichiers `04_stock.csv`, `05_clients_des_ventes.csv`, `06_depenses.csv`.
- Ordre conseillé : Produits → Clients → État des stocks → Ventes → Clients des ventes → Dépenses.

# Vocabulaire — 29 novembre 2026

- « Tableau de pilotage » devient « Tableau de bord » partout : menu, titre de page, onglet du navigateur, exports PDF/HTML, pages d'aperçu, scripts de démarrage et documentation.

# Refonte de la barre latérale — 29 novembre 2026

- Tous les libellés tiennent sur une seule ligne (menu élargi à 264–288 px, aucun libellé tronqué à 1024, 1100, 1440 px ni dans le tiroir mobile).
- Lignes de 42 px, icônes de 20 px, repère vertical sur la page courante, filet et repère sur les sous-menus, chevrons animés.
- Pied de menu : carte utilisateur (initiales, nom complet, rôle) qui ouvre « Mon compte », puis « Conçu pour le Sénégal ».
- États survol/actif calculés à partir de la couleur du thème : le menu reste lisible quel que soit le thème choisi.

# Correctifs du 29 novembre 2026

- Import : reconnaissance automatique des colonnes usuelles (désignation, prix_vente, cout_unitaire, quantite, numero, code_client…). Les fichiers réels n'avaient pas les en-têtes exacts du modèle, ce qui obligeait à tout associer à la main avant la confirmation.
- Import de ventes : le code client devient facultatif (vente au comptoir), ce qui permet d'importer un fichier de lignes de vente détaillées.
- Import : étape 1 sur 2 / étape 2 sur 2 explicites (« rien n'est encore enregistré »), bouton de confirmation en haut de l'aperçu, bilan avec liens vers les données et période des ventes importées.
- Page compte : nom complet en grand titre, rôle dessous.
- « Modifier votre mot de passe » sur une seule ligne ; « Mot de passe oublié ? » centré sur la page de connexion.

# Révision qualité et sécurité — 28 novembre 2026

## Sécurité
- `DEBUG` désactivé par défaut ; clé secrète obligatoire en production ; cookies sécurisés, HSTS, WhiteNoise pour les fichiers statiques.
- Connexion : verrou temporaire après 5 échecs (cache), adresse IP lue depuis `X-Forwarded-For` uniquement si `TRUST_X_FORWARDED_FOR=True`, échecs tracés dans le journal d’audit (lecture seule dans l’admin).
- Équipe : ajout par adresse e-mail avec message identique que le compte existe ou non (plus de liste des utilisateurs) ; l’administrateur seul gère les administrateurs ; le dernier administrateur ne peut être ni retiré ni rétrogradé ; retrait de membre par POST.
- Rôle employé : plus d’accès aux clients, anomalies, recommandations, automatisations, simulateur, rapports ; marges et score financier masqués ; API recommandations réservée aux rôles d’analyse.

## Corrections métier
- Import : lignes de vente identiques conservées, ré-import idempotent, CSV Windows (cp1252), ODS avec lignes vides, classeur Excel sans feuille active.
- Score de performance : barème de marge cible 35 %, finances masquées pour l’employé.
- Anomalies : uniquement les hausses atypiques, anciennes anomalies automatiques résolues.
- Recommandations : plus d’alerte de marge sans chiffre d’affaires, pas de doublon de recommandations traitées.
- Nouveaux clients : première vente terminée dans la période.
- Prévisions : jours de fermeture (dimanche) comptés à zéro, profil hebdomadaire.
- Assistant : « ça » compris, « classement sur 30 jours » ne déclenche plus un top N erroné.
- Objectifs : paramètre invalide → 404 au lieu d’une erreur serveur.

## Fonctions ajoutées
- Modifier un produit, annuler une vente (remise en stock tracée), retirer un membre.

## Interface
- Menu adapté au rôle, icônes uniques par rubrique, groupe actif ouvert, pied de menu jamais rogné (le menu défile).
- Formulaire de vente refait (libellés lisibles, « Retirer cet article »), champs homogènes.
- Pages 403, 404 et 500 intégrées à l’interface.
- Graphiques : étiquettes raccourcies pour éviter les chevauchements, mois en cours signalé « (en cours) », bundle Plotly allégé (4,5 Mo → 1 Mo).
- Cibles tactiles, focus clavier visible, tableaux défilants sur mobile.
- Modèles d’import en français avec ligne d’exemple ; note : l’import de ventes ne modifie pas le stock.
- Export CSV avec décimales à la virgule.

## Déploiement
- `requirements.txt` : whitenoise, gunicorn, psycopg ; `docker-compose.yml` : base accessible uniquement en local, mot de passe obligatoire via l’environnement.

# Changements de cette livraison

## Nouveaux parcours utilisables

- Produit : saisie du prix et du coût, stock initial, seuil et mouvement d’inventaire.
- Vente : plusieurs lignes, prix proposé, total dans le formulaire, contrôles serveur, référence unique et décrément atomique du stock.
- Journal des ventes : recherche et pagination de 25 transactions.
- Dépenses : formulaire alimentant les indicateurs financiers.
- Objectifs : cible, période, réalisation déclarée et mise à jour avec contrôle de l’entreprise.
- Diagnostic : signaux expliqués, indicateurs justificatifs et accès aux actions.
- Maturité : six axes déclaratifs, calcul explicite, historique et feuille de route.
- Sauvegarde : commande Django sauvegarder et sauvegarde avant les migrations du lanceur Windows.

## Corrections et présentation

- Intégration des correctifs antérieurs sur l’assistant, l’import et les stocks.
- Barème de performance remplacé par des règles traçables, sans notes par défaut sur les dimensions non évaluées.
- Correction des comparaisons Decimal/float, des périodes de comparaison mensuelle et de la segmentation client.
- Refus des prévisions fondées sur une série devenue ancienne ; exclusion des ventes futures.
- Réduction du risque d’injection dans les graphiques : données transmises avec json_script.
- Chargement des graphiques ventes, finances et prévisions après la disponibilité des scripts.
- Conservation des préférences de thème entre les pages.
- Interface claire verte, accents dorés, formulaires structurés et accès rapides.
- Retrait des mini-courbes décoratives sans lien avec les données.
- PDF du tableau de bord : seconde page avec graphique et méthode du score.

## Code principal

- apps/core/workspace.py : nouveaux parcours et permissions.
- services/operations.py : transaction de vente et mouvements de stock.
- apps/core/forms.py : formulaires et validation des entrées.
- services/analytics/ : indicateurs, score, assistant et segmentation.
- templates/ et static/ : interface et interactions.
- apps/core/test_regeneration.py : régressions et tests d’intégration.
- DEMARRER.cmd / DEMARRER.ps1 : lancement Windows.

## Refonte « votre entreprise » (décembre 2026)
- Onboarding : « Continuer vers votre entreprise », champ « Statut juridique » (liste déroulante), bouton « Créer ».
- Retraits : automatisation n8n, Équipe et rôles, journal d'audit (migration 0007 : exécuter `python manage.py migrate`).
- Données et import : suppression par type de données importées, avec confirmation.
- Diagnostic : blocs « À surveiller » sur toute la largeur, nouvel affichage.
- Assistant : questions chiffrées calculées localement ; questions libres confiées à l'IA si `ANTHROPIC_API_KEY` est renseignée dans `.env`.

## Interface compacte et parcours d'inscription simplifié (décembre 2026)
- Connexion : nouveau slogan ; champs 38 px / 400 px max (variables dans `static/css/compact.css`).
- Inscription : « Créer votre compte » envoie un e-mail (« Votre compte a été créé » + lien « Continuer vers votre entreprise ») ; page de confirmation supprimée ; lien signé valable 3 jours.
- E-mail : console en développement ; SMTP via EMAIL_HOST, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD, EMAIL_PORT, EMAIL_USE_TLS dans .env (si DEBUG=False).
- Configuration de l'entreprise : sans « Étape 1 », puis écran de succès 5 s et deux boutons (route `company_created`).
- Tableau de bord : blocs Recommandations, Priorités, Dernières ventes, Catégories et Prévisions retirés (accessibles via Actions rapides).
- Sous-titres supprimés et modules renommés selon le cahier des charges.

## Envoi réel des e-mails
- Renseigner `EMAIL_HOST_USER` et `EMAIL_HOST_PASSWORD` dans `.env` (Gmail : mot de passe d'application) suffit : SMTP, port 587 et TLS sont réglés automatiquement.
- Sans identifiants, les e-mails restent affichés dans la console du serveur (aucun envoi réel).
- Test : `python manage.py tester_email votre.adresse@exemple.com`.
- Configuration guidée : `python manage.py configurer_email` (demande l'adresse Gmail et le mot de passe d'application, teste la connexion, écrit `.env`, envoie un e-mail de test).

## Optimisation fonctionnelle et refonte (décembre 2026)
- Création d'entreprise → tableau de bord avec message temporaire ; invite à importer si aucune donnée.
- Bannières vidéo (tableau de bord, Diagnostic) : déposer `static/video/banniere-ca.mp4` ; image de remplacement et respect de « réduire les animations ».
- Chatbot flottant et page Assistant partageant le même moteur (`static/js/assistant-ia.js`, endpoint `assistant_inline`) ; conversation conservée.
- Centre d'alertes réel (`services/analytics/alerts.py`) : détection, déduplication, résolution automatique.
- E-mail de bienvenue HTML, renvoi sécurisé, configuration guidée (`configurer_email`).
- Centre d'importation (`apps/core/import_center.py`, `import_views.py`, `import_parsing.py`) : multi-fichiers et multi-feuilles, reconnaissance automatique, mémorisation des colonnes, contrôle simulé, progression réelle, rapports, lignes à corriger, gestion et suppression des imports.
- Design system : voir `DESIGN_SYSTEM.md`. Tests : voir `RAPPORT_TESTS.md`.
- Migrations à appliquer : `python manage.py migrate` (0008, 0009).
