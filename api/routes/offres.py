"""Offres collectées et notées (page Offres)."""

import json
import sqlite3
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from api.base import ouvrir_base
from api.schemas import Offre
from src import bd
from src.candidat.profil import profil_en_cache

router = APIRouter(tags=["offres"])


def en_reponse(offre: sqlite3.Row) -> dict:
    """Une ligne de la base, prête à envoyer : les listes stockées en JSON sont décodées."""
    return {
        **dict(offre),
        "points_forts": json.loads(offre["points_forts"]),
        "points_vigilance": json.loads(offre["points_vigilance"]),
    }


@router.get("/offres")
def lister_offres(jours: Annotated[int, Query(ge=1, le=bd.AGE_MAX_JOURS)] = bd.AGE_MAX_JOURS) -> list[Offre]:
    profil = profil_en_cache()
    if profil is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Aucun profil : importe ton CV depuis la page Profil.")
    _, hash_profil = profil
    with ouvrir_base() as c:
        offres = bd.classement(c, hash_profil, jours)
    return [en_reponse(offre) for offre in offres]
