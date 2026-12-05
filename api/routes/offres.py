"""Offres collectées et notées (page Offres)."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from api.base import ouvrir_base
from api.schemas import Offre
from src import bd
from src.candidat.profil import profil_en_cache

router = APIRouter(tags=["offres"])


@router.get("/offres")
def lister_offres(jours: Annotated[int, Query(ge=1, le=bd.AGE_MAX_JOURS)] = bd.AGE_MAX_JOURS) -> list[Offre]:
    profil = profil_en_cache()
    if profil is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Aucun profil : importe ton CV depuis la page Profil.")
    _, hash_profil = profil
    with ouvrir_base() as c:
        offres = bd.classement(c, hash_profil, jours)
    return [dict(offre) for offre in offres]
