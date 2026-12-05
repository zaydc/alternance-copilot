"""Offres collectées et notées (page Offres)."""

from fastapi import APIRouter

from api.base import ouvrir_base
from api.schemas import Offre
from src import bd

router = APIRouter(tags=["offres"])


@router.get("/offres")
def lister_offres() -> list[Offre]:
    with ouvrir_base() as c:
        offres = bd.offres_actives(c)
    return [dict(offre) for offre in offres]
