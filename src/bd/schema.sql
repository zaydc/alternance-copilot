-- Schéma de la base SQLite, exécuté à chaque connexion (CREATE TABLE IF NOT EXISTS : sans effet si la table
-- existe déjà). Une colonne ajoutée à une table existante se déclare aussi dans COLONNES_AJOUTEES
-- (connexion.py), qui la crée dans les bases déjà installées.
CREATE TABLE IF NOT EXISTS offres (
    id                     TEXT PRIMARY KEY,
    source                 TEXT,
    titre                  TEXT NOT NULL,
    entreprise             TEXT,
    description_entreprise TEXT,
    adresse                TEXT,
    latitude               REAL,
    longitude              REAL,
    distance_km            REAL,
    description            TEXT,
    codes_rome             TEXT,  -- liste JSON
    niveau_diplome         TEXT,
    types_contrat          TEXT,  -- liste JSON
    debut_contrat          TEXT,
    duree_mois             INTEGER,
    teletravail            TEXT,
    date_publication       TEXT,
    date_expiration        TEXT,
    url_candidature        TEXT,
    exclusion              TEXT,  -- raison de masquer l'offre (organisme de formation), NULL sinon
    premiere_vue           TEXT NOT NULL,
    derniere_vue           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entreprises (
    id              TEXT PRIMARY KEY,
    siret           TEXT,
    nom             TEXT,
    adresse         TEXT,
    latitude        REAL,
    longitude       REAL,
    distance_km     REAL,
    taille          TEXT,
    secteur         TEXT,
    telephone       TEXT,
    url_candidature TEXT,
    exclusion       TEXT,
    premiere_vue    TEXT NOT NULL,
    derniere_vue    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notations (
    offre_id          TEXT NOT NULL REFERENCES offres(id),
    profil_hash       TEXT NOT NULL,
    score             INTEGER NOT NULL,  -- score global pondéré, calculé en Python
    score_technique   INTEGER NOT NULL,
    score_niveau      INTEGER NOT NULL,
    score_rythme      INTEGER NOT NULL,
    score_distance    INTEGER NOT NULL,
    justification     TEXT,
    points_forts      TEXT,  -- liste JSON
    points_vigilance  TEXT,  -- liste JSON
    date              TEXT NOT NULL,
    PRIMARY KEY (offre_id, profil_hash)
);

CREATE TABLE IF NOT EXISTS emails (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    entreprise_id   TEXT NOT NULL REFERENCES entreprises(id),
    objet           TEXT NOT NULL,
    corps           TEXT NOT NULL,
    note_linkedin   TEXT,  -- note d'invitation LinkedIn (300 caractères max)
    ce_que_fait     TEXT,  -- résumé de l'activité trouvé sur le web
    personnalise    INTEGER NOT NULL,  -- 0 si aucune information fiable trouvée
    site_web        TEXT,
    page_carrieres  TEXT,
    emails_publics  TEXT,  -- liste JSON : adresses publiées par l'entreprise, avec leur source
    sources         TEXT,  -- liste JSON d'URL
    date            TEXT NOT NULL
);

-- Suivi : une ligne par candidature envoyée (spontanée ou sur offre)
CREATE TABLE IF NOT EXISTS candidatures (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    entreprise_id   TEXT REFERENCES entreprises(id),
    offre_id        TEXT REFERENCES offres(id),
    email_id        INTEGER REFERENCES emails(id),
    nom             TEXT NOT NULL,  -- entreprise ou intitulé de l'offre
    destinataire    TEXT,           -- adresse, nom du contact LinkedIn...
    canal           TEXT NOT NULL,  -- email, linkedin, formulaire, offre
    statut          TEXT NOT NULL DEFAULT 'envoyée',  -- envoyée, relancée, entretien, refus, sans suite
    nb_relances     INTEGER NOT NULL DEFAULT 0,
    date_envoi      TEXT NOT NULL,
    derniere_action TEXT NOT NULL,  -- date du dernier envoi (candidature ou relance)
    notes           TEXT
);

-- Historique des exécutions automatiques (tâche planifiée ou ouverture de l'application)
CREATE TABLE IF NOT EXISTS executions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    date              TEXT NOT NULL,
    origine           TEXT NOT NULL,  -- planifiée, application
    nouvelles_offres  INTEGER,
    offres_notees     INTEGER,        -- NULL si la notation n'était pas prévue ce jour-là
    erreur            TEXT
);

-- Compétences absentes du CV sur lesquelles l'utilisateur s'est prononcé (avec preuve éventuelle)
CREATE TABLE IF NOT EXISTS competences_declarees (
    cle          TEXT PRIMARY KEY,  -- nom normalisé
    nom          TEXT NOT NULL,
    statut       TEXT NOT NULL,     -- confirmée (preuve jugée convaincante), déclarée (sans preuve convaincante), absente
    description  TEXT,
    lien         TEXT,
    verdict      TEXT,              -- avis de Claude sur la preuve
    resume_cv    TEXT,              -- formulation courte utilisable dans un CV
    date         TEXT NOT NULL
);

-- Compétences demandées par une offre et absentes du profil (cache de l'analyse)
CREATE TABLE IF NOT EXISTS analyses_offres (
    offre_id     TEXT NOT NULL,
    profil_hash  TEXT NOT NULL,
    competences  TEXT NOT NULL,     -- liste JSON
    date         TEXT NOT NULL,
    PRIMARY KEY (offre_id, profil_hash)
);

CREATE TABLE IF NOT EXISTS cv_adaptes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    offre_id     TEXT NOT NULL,
    chemin_pdf   TEXT NOT NULL,
    changements  TEXT NOT NULL,     -- liste JSON : avant, après, pourquoi
    alertes      TEXT NOT NULL,     -- liste JSON
    conseil      TEXT,
    date         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lettres_adaptees (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    offre_id     TEXT NOT NULL,
    chemin_pdf   TEXT NOT NULL,
    objet        TEXT NOT NULL,
    paragraphes  TEXT NOT NULL,     -- liste JSON, pour pouvoir régénérer le PDF sans rappeler Claude
    date         TEXT NOT NULL
);

-- Résultats Hunter.io : une recherche coûte un crédit, on ne la refait jamais
CREATE TABLE IF NOT EXISTS recherches_hunter (
    cle       TEXT PRIMARY KEY,  -- entreprise | type de recherche | paramètres
    resultat  TEXT NOT NULL,     -- réponse JSON de Hunter
    date      TEXT NOT NULL
);

-- Contact Hunter.io le plus pertinent à qui écrire, choisi par Claude parmi les adresses trouvées
CREATE TABLE IF NOT EXISTS recommandations_contact (
    entreprise_id  TEXT PRIMARY KEY,
    email          TEXT NOT NULL,
    raison         TEXT NOT NULL,
    date           TEXT NOT NULL
);

-- Offres trouvées ailleurs (LinkedIn, site d'entreprise...) et collées par l'utilisateur.
-- Table séparée des offres de l'API : elles ne doivent pas fausser la notion de « dernière collecte ».
CREATE TABLE IF NOT EXISTS offres_externes (
    id          TEXT PRIMARY KEY,  -- « ext-<empreinte du texte> »
    titre       TEXT NOT NULL,
    entreprise  TEXT,
    lien        TEXT,
    texte       TEXT NOT NULL,
    date        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS relances (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    candidature_id  INTEGER NOT NULL REFERENCES candidatures(id),
    objet           TEXT NOT NULL,
    corps           TEXT NOT NULL,
    date_redaction  TEXT NOT NULL,
    date_envoi      TEXT  -- NULL tant que la relance n'est pas envoyée
);

-- File de préparation des candidatures spontanées (recherche web, email, CV adapté), traitée en arrière-plan
CREATE TABLE IF NOT EXISTS preparations (
    entreprise_id  TEXT PRIMARY KEY,
    statut         TEXT NOT NULL,  -- en attente, en cours, prête, échec, écartée (pas pour moi : plus proposée)
    erreur         TEXT,
    date_demande   TEXT NOT NULL,
    date_maj       TEXT NOT NULL
);
