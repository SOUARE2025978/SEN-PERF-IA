# Design System SEN-PERF AI

Le design system est porté par des **variables CSS centralisées** : une modification de variable se répercute partout, en
mode clair, sombre et avec les couleurs personnalisées (la personnalisation de l'utilisateur redéfinit ces mêmes variables).

## Jetons (static/css/app.css et compact.css)
| Jeton | Rôle |
|---|---|
| `--accent`, `--accent2` | Couleur d'action et de marque (vert-teal), personnalisable |
| `--ink`, `--muted`, `--line`, `--bg`, `--card` | Texte, texte secondaire, filets, fond, surfaces |
| `--good`, `--warn`, `--danger` | Couleurs sémantiques : réussite, vigilance, erreur/priorité haute |
| `--titre-page` (1,5 rem), `--sous-titre` (0,85 rem) | Hiérarchie typographique des pages |
| `--champ-hauteur` (38 px), `--champ-largeur` (400 px) | Champs de saisie |

## Composants réutilisables
| Composant | Fichier | Usage |
|---|---|---|
| Boutons `.btn`, `.btn.primary`, `.btn.danger`, `.btn.ghost`, `.btn.small` | app.css, compact.css | Actions |
| Pastilles de statut `.tag`, `.imp-badge`, `.imp-statut` | compact.css, import.css | Priorité, reconnaissance, statut |
| Bloc `.imp-bloc` | import.css | Section de contenu |
| Alerte `.alerte` | compact.css | Notification détectée (titre, description, date, priorité, recommandation) |
| Conversation `.ia-*` | assistant.css | Chatbot flottant et page Assistant (mêmes composants) |
| Tableaux en cartes `.imp-cartes` | import.css | Tableaux de suivi sur petits écrans |
| Vidéo de fond `.video-fond` | compact.css | Bannières du tableau de bord et du Diagnostic |
| États vides | alertes, imports, tableau de bord | « Aucune alerte active. », « Commencez par vos données », « Rien d'enregistré. » |

## Règles
- Aucune couleur écrite en dur dans les composants récents : tout passe par les jetons ci-dessus.
- Animations discrètes ; `prefers-reduced-motion` désactive la vidéo de fond et les points de chargement.
- Focus clavier visible sur tous les contrôles ; libellés accessibles (`aria-label`, rôles `log`, `dialog`, `alert`, `status`).
- Mobile : tableaux de suivi en cartes, champ de conversation en bas d'écran, aucun défilement horizontal (vérifié à 390 px).

## Limite connue
Les pages historiques non retouchées conservent leur composition d'origine ; seul le socle de jetons et les écrans refondus
(connexion, tableau de bord, Diagnostic, alertes, assistant, importation) suivent pleinement ce système.
