"""Candidatures spontanées : les entreprises et les candidatures que Claude a préparées pour elles."""

import json
import re
import sqlite3
from pathlib import Path

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse

from api.base import ouvrir_base
from api.schemas import Candidature, Dossier, Entreprise, Fiche, NouvelleCandidature, Selection
from src import bd
from src.candidat.profil import CHEMIN_CV
from src.candidatures import preparation
from src.candidatures.candidature import lire_signature
from src.candidatures.cibles import PREFIXE_ENTREPRISE
from src.destinataires import contacts, hunter
from src.documents import cv_adapte, lettre
from src.documents.cv_adapte import DOSSIER_CV
from src.documents.lettre import DOSSIER_LETTRES

router = APIRouter(tags=["entreprises"])

# Canal conseillé, dans l'ordre de la file : les candidatures les plus rapides à envoyer d'abord
CANAUX = ["email", "site", "contact"]

ADRESSE_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", re.IGNORECASE)
SALUTATION_GENERIQUE = re.compile(r"^\s*Madame\s*,\s*Monsieur\s*,?", re.IGNORECASE)


def nom_contact(trouvees: list[dict], adresse: str) -> str | None:
    """« Prénom Nom » du contact trouvé par annuaire à cette adresse, si son nom est connu (pas un contact@)."""
    contact = next((t for t in trouvees if t["email"].lower() == adresse.lower()), None)
    return contact["poste"].split(" · ")[0] if contact and " · " in contact["poste"] else None


def texte_final(corps: str, nom: str | None, annuaire: bool, signature: str) -> str:
    """Le message tel qu'il partira : « Bonjour Prénom Nom » quand on connaît la personne, la mention RGPD quand
    l'adresse vient d'un annuaire (article 14), puis la signature."""
    if nom:
        corps = SALUTATION_GENERIQUE.sub(f"Bonjour {nom},", corps, count=1)
    if annuaire:
        corps = f"{corps}\n\n{hunter.MENTION_RGPD}"
    return f"{corps}\n\n{signature}"


def retrouver(chemin_enregistre: str, dossier: Path) -> Path | None:
    """Le PDF dont la base garde le chemin. Ce chemin est absolu : si le projet a été déplacé depuis, le fichier
    est retrouvé par son nom dans le dossier où il a été rangé."""
    for chemin in (Path(chemin_enregistre), dossier / Path(chemin_enregistre).name):
        if chemin.exists():
            return chemin
    return None


def cv_a_joindre(c: sqlite3.Connection, entreprise_id: str) -> tuple[Path, bool] | None:
    """(fichier, adapté ?) : le dernier CV adapté à l'entreprise, sinon le CV du profil, sinon rien."""
    versions = bd.cv_adaptes(c, PREFIXE_ENTREPRISE + entreprise_id)
    adapte = retrouver(versions[0]["chemin_pdf"], DOSSIER_CV) if versions else None
    if adapte:
        return adapte, True
    return (CHEMIN_CV, False) if CHEMIN_CV.exists() else None


def lettre_a_joindre(c: sqlite3.Connection, entreprise_id: str) -> Path | None:
    """La dernière lettre de motivation rédigée pour l'entreprise, s'il y en a une."""
    versions = bd.lettres_adaptees(c, PREFIXE_ENTREPRISE + entreprise_id)
    return retrouver(versions[0]["chemin_pdf"], DOSSIER_LETTRES) if versions else None


def lettre_redigee(c: sqlite3.Connection, entreprise_id: str) -> dict | None:
    """La dernière lettre rédigée pour l'entreprise, à relire sur sa fiche."""
    versions = bd.lettres_adaptees(c, PREFIXE_ENTREPRISE + entreprise_id)
    if not versions:
        return None
    derniere = versions[0]
    return {
        "objet": derniere["objet"],
        "paragraphes": json.loads(derniere["paragraphes"]),
        "date": derniere["date"],
        "versions": len(versions),
        "pdf": retrouver(derniere["chemin_pdf"], DOSSIER_LETTRES) is not None,
    }


def cv_redige(c: sqlite3.Connection, entreprise_id: str) -> dict | None:
    """Le dernier CV adapté à l'entreprise : ce qui a changé, les alertes et le conseil de Claude."""
    versions = bd.cv_adaptes(c, PREFIXE_ENTREPRISE + entreprise_id)
    if not versions:
        return None
    dernier = versions[0]
    return {
        "changements": json.loads(dernier["changements"]),
        "alertes": json.loads(dernier["alertes"]),
        "conseil": dernier["conseil"],
        "date": dernier["date"],
        "versions": len(versions),
        "pdf": retrouver(dernier["chemin_pdf"], DOSSIER_CV) is not None,
    }


def dossier(c: sqlite3.Connection, entreprise: sqlite3.Row) -> dict:
    """Tout ce qu'il faut pour candidater : le dernier email rédigé, les adresses classées, le canal conseillé."""
    email = bd.emails_entreprise(c, entreprise["id"])[0]
    recommandation = bd.recommandation_contact(c, entreprise["id"])
    trouvees = hunter.resultats_connus(entreprise["id"], c)
    adresses = contacts.adresses_classees(
        json.loads(email["emails_publics"] or "[]"),
        trouvees,
        recommandation["email"] if recommandation else None,
    )
    offres = json.loads(email["offres_alternance"] or "[]")
    # Une adresse sûre d'abord ; sinon le site plutôt qu'une adresse douteuse ; sinon l'adresse douteuse, à choisir
    if adresses and adresses[0]["sure"]:
        canal = "email"
    elif email["page_carrieres"] or email["site_web"] or offres:
        canal = "site"
    else:
        canal = "email" if adresses else "contact"
    signature = lire_signature()
    cv = cv_a_joindre(c, entreprise["id"])
    return {
        "entreprise_id": entreprise["id"],
        "nom": entreprise["nom"],
        "ville": entreprise["ville"].title() if entreprise["ville"] else None,  # « SAINT-MANDE » → « Saint-Mande »
        "distance_km": entreprise["distance_km"],
        "taille": entreprise["taille"],
        "secteur": entreprise["secteur"],
        "categorie": entreprise["categorie"],
        "canal": canal,
        "objet": email["objet"],
        "corps": email["corps"],
        "ce_que_fait": email["ce_que_fait"],
        "personnalise": bool(email["personnalise"]),
        "note_linkedin": email["note_linkedin"],
        "site_web": email["site_web"],
        "page_carrieres": email["page_carrieres"],
        "offres_alternance": offres,
        "sources": json.loads(email["sources"] or "[]"),
        "adresses": [
            {**a, "texte": texte_final(email["corps"], nom_contact(trouvees, a["adresse"]), a["annuaire"], signature)}
            for a in adresses
        ],
        "texte": texte_final(email["corps"], None, False, signature),
        "liens_linkedin": [{"libelle": x, "url": url} for x, url in contacts.liens_linkedin(entreprise["nom"], [])],
        "cv": None if cv is None else "adapte" if cv[1] else "profil",
        "lettre": lettre_a_joindre(c, entreprise["id"]) is not None,
    }


def etat_entreprise(entreprise: sqlite3.Row) -> str:
    """Où en est l'entreprise, de « nouvelle » à « envoyée »."""
    if entreprise["nb_candidatures"]:
        return "envoyée"
    if entreprise["preparation"] == "écartée":
        return "écartée"
    if entreprise["preparation"] == "en cours":
        return "en préparation"
    if entreprise["preparation"] == "en attente":
        return "en file"
    if entreprise["nb_emails"]:
        return "prête"
    return "échec" if entreprise["preparation"] == "échec" else "nouvelle"


def preparable(entreprise: sqlite3.Row) -> bool:
    """Claude peut la préparer : pas encore d'email rédigé, jamais contactée, pas déjà en file. Une entreprise
    écartée ou en échec peut l'être à nouveau."""
    return (
        not entreprise["nb_emails"]
        and not entreprise["nb_candidatures"]
        and entreprise["preparation"] not in ("en attente", "en cours")
    )


def ligne_entreprise(e: sqlite3.Row) -> dict:
    """Une entreprise telle que la page l'affiche : une ligne du tableau, ou l'en-tête de sa fiche."""
    return {
        "id": e["id"],
        "nom": e["nom"],
        "ville": e["ville"].title() if e["ville"] else None,
        "distance_km": e["distance_km"],
        "taille": e["taille"],
        "effectif_min": preparation.effectif_minimum(e["taille"]),
        "categorie": e["categorie"],
        "secteur": e["secteur"],
        "etat": etat_entreprise(e),
        "preparable": preparable(e),
    }


@router.get("/entreprises")
def lister() -> list[Entreprise]:
    """Les entreprises de la dernière collecte, de la plus proche à la plus lointaine. Les filtres se font dans la
    page : environ 1 300 lignes, une seule requête."""
    with ouvrir_base() as c:
        return [ligne_entreprise(e) for e in bd.lister_entreprises(c)]


@router.get("/entreprises/{entreprise_id}")
def fiche(entreprise_id: str) -> Fiche:
    """La fiche d'une entreprise : son état, les candidatures déjà envoyées et, si Claude a rédigé un email, tout
    ce qu'il faut pour lui écrire (le même dossier que dans À envoyer), avec la lettre et le CV adapté."""
    with ouvrir_base() as c:
        # lister_entreprises calcule l'avancement (emails, candidatures, préparation) : on y cherche l'entreprise
        entreprise = next((e for e in bd.lister_entreprises(c) if e["id"] == entreprise_id), None)
        if entreprise is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Entreprise inconnue.")
        return {
            "entreprise": ligne_entreprise(entreprise),
            "erreur_preparation": entreprise["erreur_preparation"] if entreprise["preparation"] == "échec" else None,
            "candidatures": [dict(x) for x in bd.candidatures(c, entreprise_id=entreprise_id)],
            "dossier": dossier(c, entreprise) if entreprise["nb_emails"] else None,
            "versions_email": entreprise["nb_emails"],
            "lettre_redigee": lettre_redigee(c, entreprise_id),
            "cv_adapte": cv_redige(c, entreprise_id),
        }


@router.get("/a-envoyer")
def a_envoyer() -> list[Dossier]:
    """Candidatures spontanées préparées par Claude et pas encore envoyées : le canal le plus rapide d'abord
    (email, site, contact à trouver), puis l'entreprise la plus proche."""
    with ouvrir_base() as c:
        dossiers = [dossier(c, e) for e in bd.lister_entreprises(c) if preparation.a_envoyer(e)]
    return sorted(dossiers, key=lambda d: (CANAUX.index(d["canal"]), d["distance_km"]))


@router.post("/entreprises/{entreprise_id}/candidature", status_code=status.HTTP_201_CREATED)
def enregistrer_candidature(entreprise_id: str, nouvelle: NouvelleCandidature) -> Candidature:
    """« J'ai postulé sur leur site », « Je l'ai envoyée », « Invitation envoyée » : la candidature entre dans le
    suivi, sa relance sera proposée à J+7."""
    if nouvelle.canal == "email" and not ADRESSE_EMAIL.fullmatch(nouvelle.destinataire):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Indique une adresse email valide.")
    with ouvrir_base() as c:
        entreprise = bd.entreprise_par_id(c, entreprise_id)
        if entreprise is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Entreprise inconnue.")
        # On n'écrit jamais deux fois à la même personne
        if any(x["destinataire"] == nouvelle.destinataire for x in bd.candidatures(c, entreprise_id=entreprise_id)):
            raise HTTPException(status.HTTP_409_CONFLICT, f"Déjà enregistrée pour {nouvelle.destinataire}.")
        emails = bd.emails_entreprise(c, entreprise_id)
        candidature_id = bd.enregistrer_candidature(
            c,
            {
                "entreprise_id": entreprise_id,
                "email_id": emails[0]["id"] if emails else None,
                "nom": entreprise["nom"],
                "destinataire": nouvelle.destinataire,
                "canal": nouvelle.canal,
            },
        )
        return dict(bd.candidature_par_id(c, candidature_id))


@router.post("/entreprises/ecartees", status_code=status.HTTP_204_NO_CONTENT)
def ecarter(selection: Selection) -> None:
    """« Pas pour moi » : ces entreprises sortent de la file et ne seront plus proposées."""
    with ouvrir_base() as c:
        bd.ecarter_entreprises(c, selection.entreprise_ids)


@router.get("/entreprises/{entreprise_id}/cv", response_class=FileResponse)
def telecharger_cv(entreprise_id: str) -> FileResponse:
    """Le CV à joindre, en PDF : adapté à l'entreprise s'il existe, sinon celui du profil."""
    with ouvrir_base() as c:
        entreprise = bd.entreprise_par_id(c, entreprise_id)
        if entreprise is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Entreprise inconnue.")
        cv = cv_a_joindre(c, entreprise_id)
    if cv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucun CV à joindre : importe ton CV dans Profil.")
    # « Crombez_Zayd_CV_Qantev.pdf » : le nom du fichier que l'entreprise recevra
    nom = cv_adapte.nom_fichier(PREFIXE_ENTREPRISE + entreprise_id, entreprise["nom"])
    return FileResponse(cv[0], media_type="application/pdf", filename=nom)


@router.get("/entreprises/{entreprise_id}/lettre", response_class=FileResponse)
def telecharger_lettre(entreprise_id: str) -> FileResponse:
    """La lettre de motivation rédigée pour l'entreprise, en PDF."""
    with ouvrir_base() as c:
        entreprise = bd.entreprise_par_id(c, entreprise_id)
        if entreprise is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Entreprise inconnue.")
        chemin = lettre_a_joindre(c, entreprise_id)
    if chemin is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucune lettre rédigée pour cette entreprise.")
    nom = lettre.nom_fichier(PREFIXE_ENTREPRISE + entreprise_id, entreprise["nom"])
    return FileResponse(chemin, media_type="application/pdf", filename=nom)


@router.delete("/entreprises/ecartees/{entreprise_id}", status_code=status.HTTP_204_NO_CONTENT)
def retablir(entreprise_id: str) -> None:
    """« La remettre dans la liste » : l'entreprise sort de l'ensemble des écartées. DELETE, parce qu'on retire un
    élément de cet ensemble ; POST /entreprises/ecartees l'y avait ajouté."""
    with ouvrir_base() as c:
        if bd.statut_preparation(c, entreprise_id) != "écartée":
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Cette entreprise n'est pas écartée.")
        bd.retablir_entreprise(c, entreprise_id)
