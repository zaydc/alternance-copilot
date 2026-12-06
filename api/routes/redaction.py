"""Claude rédige la lettre ou adapte le CV, pour une entreprise (sa fiche) ou pour une offre (son détail), et refait
l'email d'une entreprise.

Chaque requête dure le temps du travail de Claude (20 s à 2 min), comme « Noter » : simple, et suffisant pour une
appli à un seul utilisateur. Routes en `def` : FastAPI les exécute dans un thread à part, le reste de l'API répond.
"""

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, status

from api.base import ouvrir_base
from api.documents import cv_redige, lettre_redigee
from api.routes.entreprises import dossier
from api.routes.preparations import SANS_PROFIL
from api.schemas import CvAdapte, Dossier, LettreRedigee
from src import bd
from src.candidat.profil import profil_en_cache
from src.candidatures import candidature
from src.candidatures.cibles import PREFIXE_ENTREPRISE
from src.documents import cv_adapte, cv_modele, lettre
from src.ia.llm_client import ErreurLLM

router = APIRouter(tags=["rédaction"])

# Un document à la fois : un double clic ne lance pas deux rédactions, et le quota de Claude n'est pas consommé deux fois
verrou_redaction = threading.Lock()


@contextmanager
def claude_au_travail() -> Iterator[None]:
    """Prend le verrou (409 s'il est déjà pris), traduit une erreur de Claude en 502, et rend toujours le verrou."""
    if not verrou_redaction.acquire(blocking=False):
        raise HTTPException(status.HTTP_409_CONFLICT, "Claude rédige déjà un document : attends qu'il ait fini.")
    try:
        yield
    except ErreurLLM as erreur:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(erreur)) from erreur
    finally:
        verrou_redaction.release()


def entreprise_preparee(c: sqlite3.Connection, entreprise_id: str) -> sqlite3.Row:
    """L'entreprise, si Claude l'a déjà préparée : la lettre et le CV partent de la recherche faite pour l'email."""
    entreprise = bd.entreprise_par_id(c, entreprise_id)
    if entreprise is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Entreprise inconnue.")
    if not profil_en_cache():
        raise HTTPException(status.HTTP_409_CONFLICT, SANS_PROFIL)
    if not bd.emails_entreprise(c, entreprise_id):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Claude n'a pas encore préparé cette entreprise : fais-la préparer d'abord."
        )
    return entreprise


def produire_lettre(cible: str) -> dict:
    """Claude rédige la lettre de la cible ; renvoie la lettre enregistrée, avec l'alerte s'il y en a une."""
    with claude_au_travail():
        resultat = lettre.adapter(cible)
    with ouvrir_base() as c:
        # L'alerte (lettre de deux pages) n'est pas enregistrée en base : elle n'est donnée qu'ici
        return {**lettre_redigee(c, cible), "alerte": resultat.alerte}


def produire_cv(cible: str) -> dict:
    """Claude réécrit des textes du CV pour la cible, la mise en page est vérifiée, puis le PDF créé."""
    with claude_au_travail():
        try:
            cv_adapte.adapter(cible)
        except cv_modele.ErreurModele as erreur:
            # Pas de modèle HTML du CV : à importer dans Profil
            raise HTTPException(status.HTTP_409_CONFLICT, str(erreur)) from erreur
    with ouvrir_base() as c:
        return cv_redige(c, cible)


@router.post("/entreprises/{entreprise_id}/lettre", status_code=status.HTTP_201_CREATED)
def rediger_lettre(entreprise_id: str) -> LettreRedigee:
    """« Rédiger la lettre » : une lettre d'une page, en PDF. Chaque appel en crée une nouvelle version, que
    GET /entreprises/{id}/lettre sert ensuite."""
    with ouvrir_base() as c:
        entreprise_preparee(c, entreprise_id)
    return produire_lettre(PREFIXE_ENTREPRISE + entreprise_id)


@router.post("/entreprises/{entreprise_id}/cv", status_code=status.HTTP_201_CREATED)
def adapter_cv(entreprise_id: str) -> CvAdapte:
    """« Adapter mon CV » à l'entreprise. Chaque appel crée une nouvelle version."""
    with ouvrir_base() as c:
        entreprise_preparee(c, entreprise_id)
    return produire_cv(PREFIXE_ENTREPRISE + entreprise_id)


@router.post("/entreprises/{entreprise_id}/email", status_code=status.HTTP_201_CREATED)
def refaire_email(entreprise_id: str) -> Dossier:
    """« Refaire l'email » : nouvelle recherche sur l'entreprise et nouvel email, par exemple si Claude s'est trompé
    d'entreprise. Le CV adapté et la lettre ne changent pas."""
    with ouvrir_base() as c:
        entreprise = entreprise_preparee(c, entreprise_id)
    with claude_au_travail(), ouvrir_base() as c:
        candidature.rediger_email(c, entreprise)
        return dossier(c, entreprise)


def offre_connue(c: sqlite3.Connection, offre_id: str) -> None:
    """L'offre existe et le profil aussi : la lettre et le CV partent du texte de l'offre et du profil."""
    if bd.offre_par_id(c, offre_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Offre inconnue.")
    if not profil_en_cache():
        raise HTTPException(status.HTTP_409_CONFLICT, SANS_PROFIL)


@router.post("/offres/{offre_id}/lettre", status_code=status.HTTP_201_CREATED)
def rediger_lettre_offre(offre_id: str) -> LettreRedigee:
    """« Rédiger la lettre » depuis le détail d'une offre. GET /offres/{id}/lettre sert ensuite le PDF."""
    with ouvrir_base() as c:
        offre_connue(c, offre_id)
    return produire_lettre(offre_id)


@router.post("/offres/{offre_id}/cv", status_code=status.HTTP_201_CREATED)
def adapter_cv_offre(offre_id: str) -> CvAdapte:
    """« Adapter mon CV » à une offre. Une compétence demandée par l'offre et absente du CV n'est jamais ajoutée."""
    with ouvrir_base() as c:
        offre_connue(c, offre_id)
    return produire_cv(offre_id)
