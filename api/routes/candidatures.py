"""Candidatures envoyées et leurs relances (page Suivi)."""

from fastapi import APIRouter

from api.base import ouvrir_base
from api.schemas import CandidatureSuivie
from src import bd

router = APIRouter(tags=["candidatures"])


@router.get("/candidatures")
def lister_candidatures() -> list[CandidatureSuivie]:
    """Toutes les candidatures, les plus récentes d'abord ; celles dont la relance est due sont marquées."""
    with ouvrir_base() as c:
        candidatures = bd.candidatures(c)
        a_relancer = {x["id"] for x in bd.candidatures_a_relancer(c)}
    return [{**dict(x), "a_relancer": x["id"] in a_relancer} for x in candidatures]
