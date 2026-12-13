# Frontend NEORYS

React 19 + TypeScript + Vite + Tailwind CSS 4, TanStack Query, React Router.

```bash
npm install
npm run dev        # http://localhost:5173, l'API est relayée vers http://localhost:8000 (NEORYS_API_URL)
npm run build      # vérification TypeScript + build de production
```

| Écran | Route | Rôle | Module |
|---|---|---|---|
| Connexion (comptes de démo) | `/connexion` | tous | — |
| Tableau de bord de la classe, par séance | `/cours/:code` | enseignant, admin | 1 |
| Fiche élève : maîtrise, « Pourquoi ? », hypothèses, tuteur, traces | `/cours/:code/eleves/:id` | enseignant, admin | 4, 5 |
| Mon parcours | `/moi` | élève | 4 |
| Référentiel : graphe, fiche compétence, erreurs types, interventions | `/referentiel` | enseignant, admin | 3 |
| Analyser une réponse / M'exercer | `/essai` | tous (l'élève peut enregistrer) | 5 |
| Administration | `/admin` | admin | — |

Les modules 2 (analyse des ressources) et 6 (import d'évaluation) arrivent à l'étape suivante, une fois l'extraction IA branchée.
