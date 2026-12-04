# Alternance Copilot

[![CI](https://github.com/zaydc/alternance-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/zaydc/alternance-copilot/actions/workflows/ci.yml)

Une application locale qui automatise ma recherche d'alternance en développement : elle collecte les offres, les
note par rapport à mon CV, prépare des candidatures spontanées (recherche sur l'entreprise, email, CV adapté), les
envoie depuis mon adresse universitaire et suit les relances.

À la rentrée, il reste peu d'offres et beaucoup viennent en réalité d'écoles qui remplissent leurs formations : la
candidature spontanée devient le meilleur levier, à condition d'en envoyer beaucoup, et de bien les cibler.

> **Projet personnel, usage local.** L'application tourne sur mon PC avec mon abonnement Claude ; elle n'est pas
> faite pour être déployée en ligne. Mon CV, mes candidatures et mes clés restent en local.

## Fonctionnalités

- **Candidatures spontanées en série.** 1 300 entreprises du numérique à moins de 30 km (La bonne alternance et
  annuaire officiel des entreprises). Claude en prépare en arrière-plan : recherche sur l'entreprise, contacts
  publiés, email personnalisé, CV adapté. La page « À envoyer » les présente une par une ou en envoi groupé ;
  un clic les envoie par Outlook, CV joint.
- **Offres notées.** Six sources (La bonne alternance, France Travail, Welcome to the Jungle, Apec, JobTeaser, emploi
  public), doublons et écoles filtrés, note sur 100 avec justification et points de vigilance.
- **CV et lettre adaptés.** Le CV est réécrit pour une offre ou une entreprise dans le même design, sans rien
  inventer ; la lettre de motivation tient sur une page.
- **Suivi et relances.** Chaque candidature est suivie ; la relance est proposée à J+7, déjà rédigée, et part dans
  le même fil que l'email initial.
- **Préparation d'entretien.** Un coach qui connaît le profil et l'entreprise visée, ou un recruteur simulé qui fait
  passer un entretien blanc.
- **Automatique.** Chaque matin, une tâche planifiée collecte les offres, les note trois fois par semaine, rédige
  les relances et maintient un stock de 10 candidatures prêtes.

## Fonctionnement

```
      CV (PDF)            La bonne alternance, France Travail, sites d'emploi, annuaire des entreprises
         │                                        │
         ▼                                        ▼
 extraction du profil                  collecte, nettoyage, filtres
 (Claude, JSON validé)                 (doublons, écoles, distance)
         │                                        │
         └────────────────────┬───────────────────┘
                              ▼
                            SQLite
                              │
      ┌───────────────┬───────┴───────┬────────────────┬────────────────┐
      ▼               ▼               ▼                ▼                ▼
  notation      candidatures      CV adapté        relances         entretien
  des offres    spontanées        et lettre        (J+7)            (agent + outils)
                (arrière-plan)    (HTML → PDF)
      └───────────────┴───────────────┴────────────────┴────────────────┘
                              ▼
                  interface Streamlit (locale)  ──►  envoi par Outlook
```

**Stack :** Python 3.12 (uv), SQLite, Claude Agent SDK (Sonnet), Pydantic, httpx et BeautifulSoup, Outlook (COM)
pour l'envoi, Microsoft Edge sans fenêtre pour les PDF. Interface Streamlit, en cours de remplacement par React +
TypeScript (Vite) au-dessus d'une API FastAPI.

```
src/                cœur métier, indépendant de l'interface
  config.py         chemins partagés (data/, .env, base)
  automatisation.py tâche planifiée du matin
  bd/               base SQLite : schema.sql et requêtes rangées par table
  ia/               client Claude, assistant d'entretien
  candidat/         profil extrait du CV, compétences confirmées
  offres/           collecte (toutes sources) et notation
  candidatures/     cible, email, préparation en arrière-plan, envoi Outlook, relances
  destinataires/    contacts publiés, Hunter.io, Prospeo
  documents/        CV adapté et lettre de motivation
api/                API FastAPI (une route par domaine) pour l'interface React
frontend/           interface React + TypeScript (Vite)
app.py, interface/  interface Streamlit, une page par fichier (à retirer après la migration)
tests/              tests de l'API (pytest)
scripts/            vérification des connexions, test de l'interface Streamlit, tâche planifiée
```

`src/ia/llm_client.py` est le seul module qui connaît le SDK de Claude : changer de fournisseur ne toucherait que lui.
Tout le SQL passe par `src/bd/` : `from src import bd`, puis `bd.lister_entreprises(c)`.

## Installation

Il faut Windows, [uv](https://docs.astral.sh/uv/) (il installe lui-même Python 3.12), Node.js, un abonnement
Claude Pro et un jeton de l'API La bonne alternance.

```powershell
git clone https://github.com/zaydc/alternance-copilot.git
cd alternance-copilot
uv sync                                     # crée .venv avec les versions exactes de uv.lock
npm install --prefix frontend

irm https://claude.ai/install.ps1 | iex    # CLI Claude
claude setup-token                          # jeton d'abonnement
```

Copier `.env.example` en `.env` et le remplir (seuls les deux premiers jetons sont obligatoires), puis :

```powershell
uv run python scripts\test_connexions.py    # vérifie que tout répond
uv run python -m streamlit run app.py       # ou double-clic sur « Alternance Copilot.bat »
```

La collecte automatique s'active avec `Activer la collecte automatique.bat`.

## Développement

```powershell
cd frontend
npm run dev          # API sur 127.0.0.1:8000 et interface sur localhost:5173, rechargées à chaque modification
npm run api:types    # API lancée : régénère src/schema-api.d.ts (types TypeScript des réponses de l'API)
npm run verifier     # types, lint, formatage et tests du frontend
```

Vite transmet à l'API toute requête qui commence par `/api` : côté React, `fetch('/api/compteurs')` suffit.
La documentation interactive de l'API est sur http://127.0.0.1:8000/api/docs.

Côté Python, depuis la racine : `uv run pytest` (tests), `uv run ruff check .` (lint), `uv run ruff format`
(formatage du nouveau code). Une dépendance s'ajoute avec `uv add` (ou `uv add --dev` pour un outil), jamais à la
main dans `pyproject.toml` sans `uv lock`.

## Choix techniques

- **Le LLM juge, Python calcule.** Claude note ce qui demande de comprendre l'offre (adéquation technique, niveau,
  rythme) ; la distance et le score global pondéré sont calculés en Python : déterministe, gratuit, réglable.
- **Des sorties typées.** Chaque appel à Claude renvoie du JSON décrit par un modèle Pydantic et revalidé à
  l'arrivée. En arrière-plan, une réponse ratée est réessayée ; seule une limite de l'abonnement arrête la file.
- **Le quota est la vraie contrainte.** Tout est mis en cache, l'effort de réflexion est réglé tâche par tâche,
  rien n'appelle Claude à l'affichage, et les candidatures ne sont préparées que pour maintenir le stock visé.
- **Moindre privilège.** Par défaut, Claude n'a accès à aucun outil (ni fichiers ni shell) ; la recherche web, en
  lecture seule, n'est ouverte que pour se renseigner sur une entreprise.
- **Un CV adapté qui n'invente rien.** Le CV HTML est découpé en segments et seuls les textes modifiables sont
  envoyés. Le programme refuse toute modification d'une zone protégée (identité, dates, chiffres clés), tout
  chiffre absent du parcours et toute compétence non confirmée ; la mise en page est mesurée avant l'export.
- **Préparé par la machine, envoyé par moi.** Chaque envoi, unitaire ou groupé, part sur un clic après relecture.
  Le destinataire est choisi par des règles (contact recommandé, adresse de recrutement publiée, contact vérifié) ;
  une adresse douteuse n'est jamais choisie d'office. Outlook est piloté par COM : aucun mot de passe stocké.
- **Des sources légitimes.** API officielles d'abord ; les sites d'emploi sans API sont lus comme leur page de
  recherche, sans compte et à faible cadence ; pas de scraping de LinkedIn. Les adresses viennent de l'entreprise
  elle-même ou d'un annuaire (Hunter, Prospeo), avec la mention d'origine qu'exige l'article 14 du RGPD.
- **Des filtres fondés sur les données.** Le filtre des écoles et CFA vient de l'analyse de centaines d'offres
  réelles : les organismes de formation publient au nom de leurs entreprises clientes, un filtre par secteur ne
  suffit donc pas.

## Vie privée

- `.env`, le CV, la base et les documents générés sont dans `data/`, exclu de Git.
- Le profil envoyé à Claude ne contient ni nom, ni email, ni téléphone : ils sont ajoutés localement (signature,
  en-tête de la lettre, nom du fichier).
- Les serveurs (Streamlit, API, Vite) n'écoutent que sur cet ordinateur.

## Tests

- `uv run pytest` teste l'API sur une base vide et temporaire ; `npm run test` (dans `frontend/`) teste l'interface
  React.
- À chaque push sur `main` et à chaque pull request, GitHub Actions relance ces vérifications : lint, formatage et
  tests du backend sous Windows, `npm run verifier` pour le frontend.
- `scripts\test_connexions.py` vérifie que Claude et les API répondent.
- `scripts\test_interface.py` parcourt l'interface sans navigateur (`streamlit.testing`) sur une copie de la base :
  enchaîner, envoyer, envoi groupé, écarter, chaque outil et chaque page. Claude, Outlook et les API payantes y
  sont remplacés par des doublures : rien n'est consommé ni envoyé.

## Limites

- Windows uniquement (tâche planifiée, Outlook, Edge).
- Les sites d'emploi sans API peuvent changer leurs pages : la collecte continue alors sans eux.
- Le quota de l'abonnement Claude borne le volume : environ 1 min 30 pour préparer une candidature.
- La conversation d'entretien est perdue si la page est rechargée.

## Ce que ce projet m'a appris

- Faire confiance à un LLM avec des garde-fous : sortie typée, vérifications côté programme, calcul déterministe
  hors du modèle.
- Lire la documentation d'une option de sécurité plutôt que se fier à son nom : dans le SDK, `allowed_tools`
  autorise sans confirmation mais ne restreint rien, c'est `tools` qui limite.
- Regarder les vraies données avant d'écrire une règle.
- Dire non à une fonctionnalité (le scraping de LinkedIn) et trouver une alternative légale.
