"""Candidatures envoyées et leurs relances (page Suivi)."""

from fastapi import APIRouter, HTTPException, status

from api.base import ouvrir_base
from api.schemas import CandidatureSuivie, ChangementStatut
from src import bd

router = APIRouter(tags=["candidatures"])


@router.get("/candidatures")
def lister_candidatures() -> list[CandidatureSuivie]:
    """Toutes les candidatures, les plus récentes d'abord ; celles dont la relance est due sont marquées."""
    with ouvrir_base() as c:
        candidatures = bd.candidatures(c)
        a_relancer = {x["id"] for x in bd.candidatures_a_relancer(c)}
    return [{**dict(x), "a_relancer": x["id"] in a_relancer} for x in candidatures]


@router.patch("/candidatures/{candidature_id}")
def changer_statut(candidature_id: int, changement: ChangementStatut) -> CandidatureSuivie:
    """Nouveau statut choisi dans le tableau de la page Suivi : réponse reçue, refus, candidature close..."""
    with ouvrir_base() as c:
        if bd.candidature_par_id(c, candidature_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Candidature inconnue.")
        bd.changer_statut(c, candidature_id, changement.statut)
        candidature = bd.candidature_par_id(c, candidature_id)
        a_relancer = {x["id"] for x in bd.candidatures_a_relancer(c)}
    return {**dict(candidature), "a_relancer": candidature_id in a_relancer}
