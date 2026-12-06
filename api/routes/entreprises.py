"""Candidatures spontanées : les entreprises et les candidatures que Claude a préparées pour elles."""

import json
import sqlite3

from fastapi import APIRouter, HTTPException, status

from api.base import ouvrir_base
from api.schemas import Candidature, Dossier, NouvelleCandidature, Selection
from src import bd
from src.candidatures import preparation
from src.destinataires import contacts, hunter

router = APIRouter(tags=["entreprises"])

# Canal conseillé, dans l'ordre de la file : les candidatures les plus rapides à envoyer d'abord
CANAUX = ["email", "site", "contact"]


def dossier(c: sqlite3.Connection, entreprise: sqlite3.Row) -> dict:
    """Tout ce qu'il faut pour candidater : le dernier email rédigé, les adresses classées, le canal conseillé."""
    email = bd.emails_entreprise(c, entreprise["id"])[0]
    recommandation = bd.recommandation_contact(c, entreprise["id"])
    adresses = contacts.adresses_classees(
        json.loads(email["emails_publics"] or "[]"),
        hunter.resultats_connus(entreprise["id"], c),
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
        "adresses": adresses,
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
    """« J'ai postulé sur leur site » : la candidature entre dans le suivi, sa relance sera proposée à J+7."""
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
