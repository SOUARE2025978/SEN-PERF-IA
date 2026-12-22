# Choix de dépendances — SEN-PERF AI (Windows 3.12)

**Django 5.1.4** et bibliothèques historiques : conservés depuis la référence afin d'éviter une migration implicite. Compatibilité avec Python 3.12 à vérifier sur le poste local. Plotly 5.24.1 reste présent en ressources locales ; évite CDN et infrastructure JS.

| Ajout et version épinglée | Usage | Alternatives considérées (avantages / limites) | Motif retenu |
|---|---|---|---|
| Pillow 11.1.0 | PNG export serveur et optimisation locale des images | **CairoSVG** : très bon pour SVG, dépendances Cairo problématiques sous Windows ; **capture navigateur** : fidélité HTML élevée, nécessite Chrome/Chromium et moteur de capture lourd | Pillow possède des roues Windows et ne requiert pas de navigateur sur le serveur ; PNG limité aux données numériques |
| xlrd 2.0.1 | Lecture des classeurs historiques `.xls` | **pandas** : interface commode mais dépend quand même d'un moteur XLS ; **LibreOffice** : conversion polyvalente, installation lourde et non autonome | Lecteur de format binaire dédié, sans LibreOffice ; ne gère pas XLSX |
| odfpy 1.4.1 | Lecture ODS | **pandas.read_excel(engine=odf)** : plus concis, dépend d'odfpy ; **LibreOffice** : fidèle à certains documents complexes mais exige un exécutable | Fichiers ODS simples et import direct sans suite bureautique |
| defusedxml 0.7.1 | XML sans entités dangereuses (XXE) | **xml.etree.ElementTree** : standard léger, protections moins explicites ; **lxml** : riche et rapide mais plus volumineux et nécessite gérer les options de résolution d'entités | Protection volontaire contre les entités XML non sûres ; compatibilité Windows pure Python |

## Exports : deux stratégies

- **Serveur (ReportLab pour PDF, Pillow pour PNG)** : autonome sous Windows, contrôlé par les permissions Django, pas de navigateur serveur ; mise en page à construire manuellement et graphiques non encore intégrés.
- **Client (html2canvas/Plotly.toImage + jsPDF)** : rendu proche de l'écran, mais complexité, dépendances JS additionnelles, images cross-origin et risques de différences entre navigateurs. Non retenu pour les exports officiels de cette première livraison.

Ces versions sont prévues pour une installation Windows. Elles n'ont pas toutes pu être installées/vérifiées dans cet environnement sans accès au dépôt de paquets Django.
