"""Offres collectées et notées (page Offres)."""

from fastapi import APIRouter, HTTPException, status

from api.base import ouvrir_base
from api.schemas import Offre
from src import bd
from src.candidat.profil import profil_en_cache

router = APIRouter(tags=["offres"])


@router.get("/offres")
def lister_offres() -> list[Offre]:
    profil = profil_en_cache()
    if profil is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Aucun profil : importe ton CV depuis la page Profil.")
    _, hash_profil = profil
    with ouvrir_base() as c:
        offres = bd.classement(c, hash_profil)
    return [dict(offre) for offre in offres]
