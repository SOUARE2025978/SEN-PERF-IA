# Protection des données et limites de SEN-PERF AI · 16 décembre 2026

## Avant d’utiliser les données d’une entreprise au Sénégal

Le responsable du traitement doit préciser les finalités du pilotage, les personnes habilitées et la durée de conservation. Vérifier avec un professionnel compétent les obligations applicables au titre de la loi sénégalaise n° 2008-12 relative à la protection des données à caractère personnel, son décret d’application et les formalités pertinentes auprès de la Commission de protection des données personnelles (CDP). Cette liste ne vaut pas attestation de conformité.

- Limiter les identifiants de clients et l’accès aux données financières. Informer les personnes concernées et organiser les demandes d’accès, de rectification et d’opposition selon le cadre applicable.
- Vérifier les finalités, les conditions de sous-traitance, la localisation des données et les éventuels transferts à l’étranger avant d’activer un fournisseur d’IA ou de messagerie. Les calculs locaux restent disponibles sans fournisseur IA.
- Le modèle en ligne peut recevoir la question et des indicateurs agrégés. Les filtres masquent des formats fréquents d’adresses, de numéros et de secrets. Ils ne reconnaissent pas tous les noms ni toutes les données sensibles. Éviter toute information confidentielle dans les questions. L’historique complet reste dans la base locale.
- Définir une durée de conservation pour les imports, les exports, les historiques, les rapports et les sauvegardes. Supprimer un lot n’efface pas automatiquement les chiffres des conversations et des PDF archivés.
- Garder le poste et ses sauvegardes chiffrés. La clé TOTP dépend du secret Django et d’un sel par activation. Une perte du secret exige une procédure de récupération. Ne pas diffuser les fichiers .env, .local_secret et la base.
- OUVRIR.cmd lance un serveur local de développement. Un accès public requiert notamment une configuration de production, DEBUG désactivé, HTTPS, des secrets privés, un proxy correctement configuré, des mises à jour de sécurité et des contrôles d’accès et de restauration. La limitation des tentatives doit utiliser un cache partagé si plusieurs processus servent la même instance.

## Limites métier

La rentabilité estimée dépend des coûts et frais saisis. Les alertes utilisent des seuils de gestion internes. Le classement RFM est relatif à la clientèle observée. Les dates exceptionnelles marquent des fermetures, sans prédire les variations de demande liées aux fêtes. Les tests chronologiques réduisent le risque de surestimation sans empêcher une erreur future. L’effet des plans d’action est mesuré par comparaison avant/après sans preuve de causalité. Les règles internes doivent être validées avec l’entreprise.

## Ancienne grille fonctionnelle

La grille suivante décrit la version historique. Les changements de cette livraison sont documentés dans LIRE_MOI.txt et RAPPORT_TESTS.md.

# Conformité au cahier des charges et limites

Référence : Cahier_des_charges_SEN_PERF_AI_mis_a_jour(1).docx, version 1.0, 17 pages. Le tableau distingue les fonctions réellement présentes des objectifs du projet qui restent à compléter. Une fonction présente n’équivaut pas à une certification de production.

| Référence | État de cette livraison | Réalisation et limites |
|---|---|---|
| F01 Entreprises | Présent | Gestion existante conservée ; périmètre actif contrôlé. |
| F02 Accès et rôles | Renforcé | Contrôles ajoutés aux écritures ; tests de refus et d’isolation sur les nouveaux parcours. Pas d’audit de sécurité exhaustif. |
| F03 Imports | Conservé et corrigé | Aperçu et confirmation ; lecteurs CSV, TSV, TXT, XLSX, ODS, JSON et XML testés. XLS dépend de xlrd ; pas de fichier binaire indépendant de test. |
| F04 Qualité | Partiel | Contrôles de lignes, doublons et champs ; historique des imports. Pas d’atelier complet de correction cellule par cellule. |
| F05 Tableau de bord | Amélioré | Navigation, accès aux opérations, thème vert et blanc, unités françaises, retrait des mini-courbes décoratives non issues des données. |
| F06 Indicateurs | Corrigé | Évolutions sans base de comparaison signalées ; correction float/Decimal ; dates futures exclues de l’analyse des ventes. Les coûts absents restent une limite des données. |
| F07 Performance | Révisé, partiel | Barème explicite et couverture ; dimensions non mesurées exclues. Barème interne, non validé par secteur ; configuration des poids depuis l’interface à développer. |
| F08 Maturité | Ajouté | Questionnaire sur six axes, score déclaratif, historique et feuille de route. Ne prétend pas vérifier les déclarations. |
| F09 Diagnostic | Ajouté | Priorités issues des stocks, ventes, dépenses et données manquantes ; liens vers les actions. |
| F10 Commerce | Amélioré | Vente à plusieurs articles, stock et total atomiques, journal paginé et recherche. Pas de caisse complète avec paiement, facture fiscale et clôture. |
| F11 Stocks | Amélioré | Entrées, sorties et ajustements existants ; inventaire initial et sorties de vente tracés ; contrôle des quantités. Pas de gestion multi-entrepôts. |
| F12 Clients | Corrigé | Segmentation RFM existante ; exclusion des ventes non terminées et futures ; catégorie sans achat. Pas de modèle d’attrition entraîné. |
| F13 Produits | Amélioré | Création avec prix, coût et inventaire ; contribution des ventes terminées. Tailles/couleurs possibles par références distinctes ; matrice de variantes à développer. |
| F14 Finance | Amélioré | Saisie des dépenses et résultat estimé ; pas de comptabilité complète ni rapprochement bancaire. |
| F15 Employés | Partiel | Rôles et équipe existants ; tâches et délais opérationnels à développer. |
| F16 Anomalies | Présent, limité | Détection statistique des dépenses déjà présente ; pas de modèle général couvrant toutes les données. |
| F17 Prévisions | Conservé et renforcé | Validation temporelle et métriques existantes ; refus des séries insuffisantes, discontinues ou anciennes. Pas de garantie d’exactitude ni de gestion complète de la saisonnalité. |
| F18 Risques | Partiel | Signaux expliqués par règles ; pas de score de risque composite calibré. |
| F19 Recommandations | Corrigé | Règles existantes, traitement des périodes sans comparaison, suivi des statuts ; seuil de baisse issu de l’entreprise. |
| F20 Assistant | Amélioré | Analyse locale déterministe, périodes 7/30/90 jours, comparaison du volume et du panier moyen, limites explicites. Aucun modèle génératif ni compréhension universelle. |
| F21 Simulations | Conservé | Prix, volume et coûts ; hypothèses affichées. Scénarios RH et stock non réalisés. |
| F22 Alertes | Présent, partiel | Centre d’alertes existant et accès aux priorités ; pas de surveillance planifiée locale ajoutée. |
| F23 n8n | À configurer et valider | Intégration existante conservée ; aucun envoi réel testé. Les huit automatismes du cahier des charges ne sont pas tous livrés prêts à activer. |
| F24 Rapports | Amélioré, partiel | Six exports ; PDF du tableau de bord enrichi avec graphique mensuel et priorités. Planification et envoi automatique externes à configurer. |
| F25 Sécurité | Partiel | Authentification, contrôles de rôle, journal, protection CSRF et sauvegarde SQLite. Aucun score de sécurité inventé ; production, journal des échecs de connexion et audit complet à traiter. |
| F26 Comparaison sectorielle | Non réalisé | Pas de jeu de référence fiable disponible. Aucun chiffre sectoriel inventé. |
| F27 Contexte Sénégal | Présent | Interface en français, F CFA, fuseau de Dakar, canaux de vente locaux. Les identifiants techniques du code peuvent rester en anglais. |

## Données et déploiement

- La base db.sqlite3 du paquet est identique à celle de l’archive fournie. Aucun compte ou jeu de données n’a été supprimé, ajouté ou réinitialisé dans cette base.
- Les essais utilisent une base isolée et des données synthétiques. Ils n’attestent pas l’exactitude des données réelles.
- Le programme de mise à jour remplace le code et garde la base locale, .env, .local_secret et les médias. Les écritures réelles doivent être arrêtées durant la mise à jour.
- SQLite reste le mode local. Le réglage PostgreSQL existe, mais sa mise en service et ses tests ne sont pas réalisés. Le pilote PostgreSQL devra être installé dans un environnement de production adapté.
- Le lanceur est destiné au développement local. Une publication exige une configuration de production, une mise à jour des dépendances maintenues et une vérification de sécurité.

## Prochaines étapes réellement restantes

1. Vérifier le rendu et le lanceur sur le poste Windows de l’utilisateur.
2. Valider les calculs sur un échantillon de données réelles avec les responsables métier.
3. Configurer et tester les automatismes n8n autorisés.
4. Compléter paiements, retours et variantes si ces parcours sont confirmés prioritaires.
5. Déployer et tester PostgreSQL, les sauvegardes distantes et la sécurité de production.
