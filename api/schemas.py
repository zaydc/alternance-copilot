"""Modèles des réponses de l'API.

Ils décrivent le contrat entre le serveur et l'interface : FastAPI les publie dans le schéma OpenAPI, d'où
`npm run api:types` génère les types TypeScript du frontend (frontend/src/api/schema.d.ts).
"""

from typing import Literal

from pydantic import BaseModel, Field

from src.candidat.profil import Profil


class Sante(BaseModel):
    statut: Literal["ok"] = "ok"


class Compteurs(BaseModel):
    """Ce qui attend l'utilisateur, affiché dans la navigation quelle que soit la page."""

    a_envoyer: int = Field(description="Candidatures préparées par Claude, prêtes à partir")
    a_relancer: int = Field(description="Candidatures sans réponse dont la relance est due")


class Candidature(BaseModel):
    """Une candidature enregistrée, pour suivre sa relance."""

    id: int
    statut: str
    date_envoi: str


class Offre(BaseModel):
    """Une offre notée pour le profil actuel : une carte de la page Offres."""

    offre_id: str
    titre: str
    entreprise: str | None
    adresse: str | None
    distance_km: float | None
    url_candidature: str | None
    source: str | None
    date_publication: str
    score: int
    score_technique: int
    score_niveau: int
    score_distance: int
    score_rythme: int
    justification: str | None
    points_forts: list[str]
    points_vigilance: list[str]
    candidature: Candidature | None


class Notation(BaseModel):
    """Bilan du bouton « Noter » : combien d'offres Claude vient de noter."""

    notees: int


class RelanceEnAttente(BaseModel):
    """Relance rédigée par Claude, à relire puis envoyer."""

    id: int
    objet: str
    corps: str


class CandidatureSuivie(BaseModel):
    """Une ligne de la page Suivi : une candidature envoyée et où elle en est."""

    id: int
    nom: str
    canal: str
    destinataire: str | None
    statut: str
    nb_relances: int
    date_envoi: str
    a_relancer: bool
    relance: RelanceEnAttente | None


class ChangementStatut(BaseModel):
    """Corps de PATCH /api/candidatures/{id} : le nouveau statut choisi dans le tableau."""

    statut: Literal["envoyée", "relancée", "entretien", "refus", "sans suite"]


class Adresse(BaseModel):
    """Une adresse où écrire, la meilleure d'abord (classement de contacts.adresses_classees)."""

    adresse: str
    sure: bool = Field(description="Assez fiable pour être choisie d'office")
    annuaire: bool = Field(description="Trouvée par un annuaire, pas publiée par l'entreprise : mention RGPD")
    detail: str
    source: str | None
    texte: str = Field(description="Le message prêt à partir vers cette adresse : salutation, mention RGPD, signature")


class OffreSite(BaseModel):
    """Offre d'alternance publiée sur le site de l'entreprise."""

    titre: str
    url: str


class Lien(BaseModel):
    libelle: str
    url: str


class Dossier(BaseModel):
    """Une candidature spontanée préparée par Claude : une carte de la page À envoyer."""

    entreprise_id: str
    nom: str
    ville: str | None
    distance_km: float
    taille: str | None
    secteur: str | None
    categorie: str | None
    canal: Literal["email", "site", "contact"]
    objet: str
    corps: str
    ce_que_fait: str | None
    personnalise: bool
    note_linkedin: str | None
    site_web: str | None
    page_carrieres: str | None
    offres_alternance: list[OffreSite]
    sources: list[str]
    adresses: list[Adresse]
    texte: str = Field(description="Le message signé, pour une adresse saisie à la main")
    liens_linkedin: list[Lien] = Field(description="Recherches LinkedIn à ouvrir soi-même (pas de scraping)")
    cv: Literal["adapte", "profil"] | None = Field(
        description="Le CV à joindre : adapté à l'entreprise, celui du profil, ou aucun"
    )
    lettre: bool = Field(description="Une lettre de motivation rédigée pour l'entreprise est à télécharger")


class Entreprise(BaseModel):
    """Une ligne du tableau de la page Entreprises."""

    id: str
    nom: str
    ville: str | None
    distance_km: float
    taille: str | None
    effectif_min: int | None = Field(description="« 50-99 » → 50 : pour filtrer par effectif")
    categorie: str | None
    secteur: str | None
    etat: Literal["nouvelle", "en file", "en préparation", "prête", "envoyée", "écartée", "échec"]
    preparable: bool = Field(description="Claude peut la préparer : ni rédigée, ni contactée, ni déjà en file")


class CandidatureEnvoyee(BaseModel):
    """Une candidature déjà envoyée à l'entreprise, rappelée en haut de sa fiche."""

    id: int
    canal: str
    destinataire: str | None
    statut: str
    date_envoi: str


class LettreRedigee(BaseModel):
    """La dernière lettre de motivation rédigée par Claude pour l'entreprise ou l'offre."""

    objet: str
    paragraphes: list[str]
    date: str
    versions: int = Field(description="Nombre de lettres rédigées pour cette entreprise ou cette offre")
    pdf: bool = Field(description="Le PDF est retrouvé dans data/ : on peut le télécharger")
    alerte: str | None = Field(None, description="Juste après la rédaction : la lettre déborde d'une page")


class Changement(BaseModel):
    """Un texte du CV réécrit par Claude, et pourquoi."""

    section: str
    avant: str
    apres: str
    pourquoi: str


class CvAdapte(BaseModel):
    """Le dernier CV adapté par Claude à l'entreprise ou à l'offre."""

    changements: list[Changement]
    alertes: list[str] = Field(description="Ce que la vérification a refusé ou annulé, à relire")
    conseil: str | None
    date: str
    versions: int
    pdf: bool


class DocumentsOffre(BaseModel):
    """Ce que Claude a déjà rédigé pour une offre : à relire et à télécharger depuis son détail."""

    lettre: LettreRedigee | None
    cv: CvAdapte | None


class Fiche(BaseModel):
    """La fiche d'une entreprise : où elle en est, de quoi lui écrire, et les documents que Claude a rédigés."""

    entreprise: Entreprise
    erreur_preparation: str | None = Field(description="Pourquoi la préparation par Claude a échoué")
    candidatures: list[CandidatureEnvoyee]
    dossier: Dossier | None = Field(description="De quoi lui écrire, si Claude a rédigé un email")
    versions_email: int = Field(description="Nombre d'emails rédigés : « Refaire l'email » en ajoute un")
    lettre_redigee: LettreRedigee | None
    cv_adapte: CvAdapte | None


class NouvelleCandidature(BaseModel):
    """Corps de POST /api/entreprises/{id}/candidature : par où la candidature est partie, et vers qui."""

    canal: Literal["email", "formulaire", "linkedin", "offre", "autre"]
    destinataire: str = Field(min_length=1)


class Selection(BaseModel):
    """Corps de POST /api/entreprises/ecartees : les entreprises choisies."""

    entreprise_ids: list[str] = Field(min_length=1)


class DemandePreparation(BaseModel):
    """Corps de POST /api/preparation : combien d'entreprises faire préparer par Claude."""

    nombre: int = Field(ge=1, le=10, description="Chaque préparation prend ≈ 1 min 30 de travail à Claude")


class EtatPreparation(BaseModel):
    """Où en est la préparation des candidatures par Claude, en arrière-plan."""

    en_cours: str | None = Field(description="L'entreprise que Claude prépare en ce moment")
    en_attente: int
    raison_attente: str | None = Field(description="Pourquoi la file attend : limite Claude atteinte...")
    terminees: int = Field(
        description="Préparations finies, prêtes ou en échec : quand ce nombre change, la file À envoyer a bougé"
    )


# ---------------------------------------------------------------- Contacts : qui écrire dans l'entreprise


class Dirigeant(BaseModel):
    """Un dirigeant déclaré au registre national des entreprises."""

    prenom: str = Field(description="Premier prénom : celui que Hunter et Prospeo attendent")
    nom: str
    qualite: str = Field(description="Président, directeur général...")


class AdressePubliee(BaseModel):
    """Une adresse publiée par l'entreprise, trouvée par Claude."""

    adresse: str
    usage: str | None
    verifiee: bool | None = Field(description="Présente sur la page source ; None : page inaccessible")
    source: str | None


class AdresseTrouvee(BaseModel):
    """Une adresse trouvée par Hunter ou Prospeo, ou déduite du format de l'entreprise."""

    email: str
    score: int = Field(description="Confiance, sur 100")
    poste: str = Field(description="« Prénom Nom · poste », quand ils sont connus")
    statut: str = Field(description="Vérification : valid, accept_all, invalid, webmail ou inconnu")


class Recommandation(BaseModel):
    """Parmi les adresses trouvées, celle que Claude conseille d'écrire en premier."""

    email: str
    raison: str


class Lien(BaseModel):
    libelle: str
    url: str


class Contacts(BaseModel):
    """Tout ce que l'on sait des personnes à contacter dans une entreprise."""

    dirigeants: list[Dirigeant]
    registre_injoignable: bool = Field(description="L'API du registre national n'a pas répondu")
    publiees: list[AdressePubliee]
    trouvees: list[AdresseTrouvee]
    recommandation: Recommandation | None
    domaine: str | None = Field(description="Domaine des adresses, déduit du site ou d'une adresse connue")
    format: str | None = Field(description="Format des adresses, s'il est connu : « prenom.nom »")
    annuaire: str | None = Field(description="Sa page sur annuaire-entreprises.data.gouv.fr")
    telephone: str | None
    liens_linkedin: list[Lien] = Field(description="Recherches LinkedIn préremplies, dirigeants compris")


class QuotaHunter(BaseModel):
    recherches: int
    verifications: int


class QuotaProspeo(BaseModel):
    credits: int


class Quotas(BaseModel):
    """Crédits restants ce mois-ci ; None : service non configuré (pas de clé dans .env) ou injoignable."""

    hunter: QuotaHunter | None
    prospeo: QuotaProspeo | None


# Un domaine : lettres, chiffres, points et tirets, puis une extension (« exemple.fr »)
MOTIF_DOMAINE = r"^[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$"


class RechercheDomaine(BaseModel):
    """Corps de POST /api/entreprises/{id}/contacts/domaine."""

    domaine: str = Field(pattern=MOTIF_DOMAINE)


class RecherchePersonne(BaseModel):
    """Corps des recherches nominatives : l'adresse d'une personne, sur le domaine de l'entreprise."""

    domaine: str = Field(pattern=MOTIF_DOMAINE)
    prenom: str = Field(min_length=1)
    nom: str = Field(min_length=1)


class AdresseCherchee(BaseModel):
    """Le résultat d'une recherche nominative."""

    adresse: str | None = Field(description="None : rien trouvé, et aucun crédit consommé")
    fournisseur: Literal["Hunter", "Prospeo"]
    statut: str | None = Field(None, description="Vérification de l'adresse déduite : invalid = à ne pas utiliser")


class FormatDomaine(BaseModel):
    """Le résultat d'une recherche sur tout le domaine."""

    format: str | None = Field(description="Format des adresses : « prenom.nom »")
    adresses: int = Field(description="Nombre d'adresses connues pour ce domaine")


# ---------------------------------------------------------------- Profil : le CV et ce qui l'accompagne


class EtatProfil(BaseModel):
    """Ce que Claude sait du candidat, et ce qui accompagne les candidatures."""

    cv: bool = Field(description="Un CV est importé")
    # Le modèle de src/candidat/profil.py, celui que Claude remplit : une seule définition pour l'extraction et l'API
    profil: Profil | None = Field(description="Extrait du CV actuel ; None : pas de CV, ou CV changé depuis")
    complements: str = Field(description="Ce que le CV ne dit pas : projet en cours, disponibilité...")
    signature: str = Field(description="Ajoutée à la fin des emails, jamais envoyée à Claude")
    modele_cv: bool = Field(description="Un modèle HTML est importé : le CV adapté est possible")


class TexteLibre(BaseModel):
    """Corps de PUT /api/profil/complements et /api/profil/signature."""

    texte: str = Field(max_length=10_000)


# ---------------------------------------------------------------- Automatisation : la tâche du matin, la collecte


class Execution(BaseModel):
    """Un passage de la tâche automatique (table executions)."""

    date: str
    origine: str = Field(description="planifiée (tâche du matin) ou application (rattrapage à l'ouverture)")
    nouvelles_offres: int | None
    offres_notees: int | None = Field(description="None : pas de notation prévue ce jour-là")
    entreprises_preparees: int | None = Field(description="None : pas de préparation lors de ce passage")
    erreur: str | None


class EtatAutomatisation(BaseModel):
    """Ce qui tourne tout seul, et quand cela a tourné pour la dernière fois."""

    tache_active: bool = Field(description="La tâche du matin est inscrite dans le Planificateur de tâches Windows")
    jours_notation: list[str] = Field(description="Jours où la tâche fait noter les offres par Claude")
    stock_cible: int = Field(description="Candidatures prêtes que Claude maintient d'avance")
    preparations_max_jour: int = Field(description="Plafond quotidien de préparations, pour ménager le quota Claude")
    preparations_du_jour: int
    derniere_collecte: str | None = Field(description="None : aucune collecte encore")
    derniere_execution: Execution | None


class BilanCollecte(BaseModel):
    """Bilan de « Collecter maintenant »."""

    offres: int
    offres_sites: int = Field(description="Dont les offres des sites d'emploi (Welcome to the Jungle, Apec...)")
    nouvelles_offres: int
    entreprises: int
    nouvelles_entreprises: int
    avertissement: str | None = Field(description="Une source d'appoint n'a pas répondu : le reste est enregistré")
