"""Offres collectées et notées (page Offres)."""

from fastapi import APIRouter

from api.base import ouvrir_base
from api.schemas import Offre
from src import bd
from src.candidat.profil import profil_en_cache

router = APIRouter(tags=["offres"])


@router.get("/offres")
def lister_offres() -> list[Offre]:
    _, hash_profil = profil_en_cache()
    with ouvrir_base() as c:
        offres = bd.classement(c, hash_profil)
    return [dict(offre) for offre in offres]
