"""Données communes à toutes les pages."""

from fastapi import APIRouter

from api.base import ouvrir_base
from api.schemas import Compteurs
from src import bd
from src.candidatures import preparation

router = APIRouter(tags=["navigation"])


@router.get("/compteurs")
def compteurs() -> Compteurs:
    """Candidatures prêtes et relances dues : les nombres affichés à côté des onglets (repris de app.py)."""
    with ouvrir_base() as c:
        pretes = sum(preparation.a_envoyer(e) for e in bd.lister_entreprises(c))
        relances = len(bd.candidatures_a_relancer(c))
    return Compteurs(a_envoyer=pretes, a_relancer=relances)
