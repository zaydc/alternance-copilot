"""Offres collectées et notées (page Offres)."""

import json
import sqlite3
import threading
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse

from api.base import ouvrir_base
from api.documents import cv_a_joindre, cv_redige, lettre_a_joindre, lettre_redigee
from api.schemas import Candidature, DocumentsOffre, Notation, Offre
from src import bd
from src.candidat.profil import profil_en_cache
from src.documents import cv_adapte, lettre
from src.ia.llm_client import ErreurLLM
from src.offres import notation

router = APIRouter(tags=["offres"])

# Une seule notation à la fois : un deuxième clic pendant qu'elle tourne ferait payer deux fois Claude
verrou_notation = threading.Lock()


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


@router.post("/offres/notation")
def noter() -> Notation:
    """« Noter » : Claude note les offres récentes pas encore notées (environ 1 min 30 par lot de 10)."""
    if profil_en_cache() is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Aucun profil : importe ton CV depuis la page Profil.")
    if not verrou_notation.acquire(blocking=False):
        raise HTTPException(status.HTTP_409_CONFLICT, "Une notation est déjà en cours.")
    try:
        return {"notees": notation.noter_offres()}
    except ErreurLLM as erreur:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(erreur)) from erreur
    finally:
        verrou_notation.release()


def offre_existante(c: sqlite3.Connection, offre_id: str) -> None:
    if bd.offre_par_id(c, offre_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Offre inconnue.")


@router.get("/offres/{offre_id}/documents")
def documents(offre_id: str) -> DocumentsOffre:
    """La lettre et le CV adapté que Claude a déjà rédigés pour l'offre. Lus à l'ouverture d'un outil, pas avec la
    liste : on ne les demande que pour l'offre qui intéresse."""
    with ouvrir_base() as c:
        offre_existante(c, offre_id)
        return {"lettre": lettre_redigee(c, offre_id), "cv": cv_redige(c, offre_id)}


@router.get("/offres/{offre_id}/cv", response_class=FileResponse)
def telecharger_cv(offre_id: str) -> FileResponse:
    """Le CV à joindre, en PDF : adapté à l'offre s'il existe, sinon celui du profil."""
    with ouvrir_base() as c:
        offre_existante(c, offre_id)
        cv = cv_a_joindre(c, offre_id)
    if cv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucun CV à joindre : importe ton CV dans Profil.")
    # « Crombez_Zayd_CV_Qantev.pdf » : le nom de l'entreprise (ou le titre de l'offre) est lu en base
    return FileResponse(cv[0], media_type="application/pdf", filename=cv_adapte.nom_fichier(offre_id))


@router.get("/offres/{offre_id}/lettre", response_class=FileResponse)
def telecharger_lettre(offre_id: str) -> FileResponse:
    """La lettre de motivation rédigée pour l'offre, en PDF."""
    with ouvrir_base() as c:
        offre_existante(c, offre_id)
        chemin = lettre_a_joindre(c, offre_id)
    if chemin is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucune lettre rédigée pour cette offre.")
    return FileResponse(chemin, media_type="application/pdf", filename=lettre.nom_fichier(offre_id))
