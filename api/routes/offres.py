"""Offres collectées et notées (page Offres)."""

import json
import sqlite3
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from api.base import ouvrir_base
from api.schemas import Candidature, Offre
from src import bd
from src.candidat.profil import profil_en_cache

router = APIRouter(tags=["offres"])


def en_reponse(offre: sqlite3.Row, candidature: sqlite3.Row | None) -> dict:
    """Une ligne de la base, prête à envoyer : les listes stockées en JSON sont décodées."""
    return {
        **dict(offre),
        "points_forts": json.loads(offre["points_forts"]),
        "points_vigilance": json.loads(offre["points_vigilance"]),
        "candidature": dict(candidature) if candidature else None,
    }


@router.get("/offres")
def lister_offres(jours: Annotated[int, Query(ge=1, le=bd.AGE_MAX_JOURS)] = bd.AGE_MAX_JOURS) -> list[Offre]:
    profil = profil_en_cache()
    if profil is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Aucun profil : importe ton CV depuis la page Profil.")
    _, hash_profil = profil
    with ouvrir_base() as c:
        offres = bd.classement(c, hash_profil, jours)
        # bd.candidatures renvoie les plus récentes d'abord : parcourues à l'envers, la plus récente l'emporte
        postulees = {x["offre_id"]: x for x in reversed(bd.candidatures(c)) if x["offre_id"]}
    return [en_reponse(offre, postulees.get(offre["offre_id"])) for offre in offres]


@router.post("/offres/{offre_id}/candidature", status_code=status.HTTP_201_CREATED)
def postuler(offre_id: str) -> Candidature:
    """« J'ai postulé » : enregistre une candidature faite sur le site de l'offre, pour suivre sa relance."""
    with ouvrir_base() as c:
        offre = bd.offre_par_id(c, offre_id)
        if offre is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Offre inconnue.")
        if bd.candidatures(c, offre_id=offre_id):
            raise HTTPException(status.HTTP_409_CONFLICT, "Une candidature est déjà enregistrée pour cette offre.")
        bd.enregistrer_candidature(
            c,
            {
                "offre_id": offre_id,
                "nom": f"{offre['titre']} ({offre['entreprise'] or 'offre'})",
                "destinataire": "plateforme de l'offre",
                "canal": "offre",
            },
        )
        candidature = bd.candidatures(c, offre_id=offre_id)[0]
    return dict(candidature)
