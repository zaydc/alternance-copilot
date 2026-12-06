"""Ce qui tourne tout seul : l'état de la tâche du matin, et « Collecter maintenant »."""

import threading

import httpx
from fastapi import APIRouter, HTTPException, status

from api.base import ouvrir_base
from api.schemas import BilanCollecte, EtatAutomatisation
from src import automatisation, bd
from src.candidatures import preparation
from src.offres import collecte

router = APIRouter(tags=["automatisation"])

# Une seule collecte à la fois : un deuxième clic relancerait 2 min 30 d'appels aux mêmes API
verrou_collecte = threading.Lock()


@router.get("/automatisation")
def etat() -> EtatAutomatisation:
    """La tâche du matin (active ou non) et son dernier passage. Gratuit, sans appel à Claude."""
    with ouvrir_base() as c:
        execution = bd.derniere_execution(c)
        derniere_collecte = bd.derniere_collecte(c)
        du_jour = bd.preparations_du_jour(c)
    return {
        # Appelée par le module (et non importée) : les tests la remplacent, schtasks n'existe que sous Windows
        "tache_active": automatisation.tache_planifiee_active(),
        "jours_notation": list(automatisation.JOURS_NOTATION.values()),
        "stock_cible": preparation.STOCK_CIBLE,
        "preparations_max_jour": preparation.PREPARATIONS_MAX_JOUR,
        "preparations_du_jour": du_jour,
        "derniere_collecte": derniere_collecte,
        "derniere_execution": dict(execution) if execution else None,
    }


@router.post("/collecte")
def collecter() -> BilanCollecte:
    """« Collecter maintenant » : offres et entreprises de toutes les sources (≈ 2 min 30, sans quota Claude).
    La requête attend la fin de la collecte, comme « Noter »."""
    if not verrou_collecte.acquire(blocking=False):
        raise HTTPException(status.HTTP_409_CONFLICT, "Une collecte est déjà en cours.")
    try:
        return collecte.collecter()
    except httpx.HTTPError as erreur:
        # La source principale (La bonne alternance) ne répond pas : rien n'est enregistré
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Échec de la collecte : {erreur}") from erreur
    finally:
        verrou_collecte.release()
