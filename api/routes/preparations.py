"""La préparation des candidatures spontanées par Claude : un processus à part, qui travaille en arrière-plan."""

import sqlite3

from fastapi import APIRouter, HTTPException, status

from api.base import ouvrir_base
from api.schemas import DemandePreparation, EtatPreparation
from src import bd
from src.candidat.profil import profil_en_cache
from src.candidatures.preparation import lancer_en_arriere_plan, selection_automatique

router = APIRouter(tags=["préparation"])

SANS_PROFIL = "Importe ton CV dans Profil : Claude en a besoin pour préparer des candidatures."


def etat(c: sqlite3.Connection) -> dict:
    """L'état de la table preparations, sous la forme attendue par la page."""
    comptes = bd.etat_preparations(c)
    return {
        "en_cours": comptes["nom_en_cours"],
        "en_attente": comptes.get("en attente", 0),
        "raison_attente": comptes["raison_attente"],
        "terminees": comptes.get("prête", 0) + comptes.get("échec", 0),
    }


@router.get("/preparation")
def lire_etat() -> EtatPreparation:
    """Où en est Claude. La page le relit toutes les 10 s tant qu'il travaille."""
    with ouvrir_base() as c:
        return etat(c)


@router.post("/preparation", status_code=status.HTTP_202_ACCEPTED)
def preparer_en_plus(demande: DemandePreparation) -> EtatPreparation:
    """« Préparer 5 de plus » : les entreprises de 50 salariés et plus les plus proches, jamais contactées, sont
    mises en file, puis Claude les prépare en arrière-plan (≈ 1 min 30 chacune).

    202 Accepted : la demande est acceptée, mais le travail se fait après la réponse.
    """
    if not profil_en_cache():
        raise HTTPException(status.HTTP_409_CONFLICT, SANS_PROFIL)
    with ouvrir_base() as c:
        entreprise_ids = selection_automatique(c, demande.nombre)
        if not entreprise_ids:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Aucune entreprise de 50 salariés et plus à préparer : choisis-en dans Entreprises.",
            )
        bd.demander_preparations(c, entreprise_ids)
        lancer_en_arriere_plan()
        return etat(c)


@router.post("/preparation/reprise", status_code=status.HTTP_202_ACCEPTED)
def reprendre() -> EtatPreparation:
    """« Relancer » : reprend la file en attente, par exemple après une limite Claude atteinte. Sans danger si Claude
    travaille déjà : un verrou empêche deux processus de préparer en même temps."""
    if not profil_en_cache():
        raise HTTPException(status.HTTP_409_CONFLICT, SANS_PROFIL)
    lancer_en_arriere_plan()
    with ouvrir_base() as c:
        return etat(c)
