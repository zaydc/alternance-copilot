"""Candidatures envoyées et leurs relances (page Suivi)."""

import sqlite3

from fastapi import APIRouter, HTTPException, status

from api.base import ouvrir_base
from api.schemas import CandidatureSuivie, ChangementStatut
from src import bd
from src.candidatures import relance
from src.candidatures.candidature import lire_signature
from src.ia.llm_client import ErreurLLM

router = APIRouter(tags=["candidatures"])


def ids_a_relancer(c: sqlite3.Connection) -> set[int]:
    """Identifiants des candidatures dont la relance est due."""
    return {x["id"] for x in bd.candidatures_a_relancer(c)}


def candidature_ou_404(c: sqlite3.Connection, candidature_id: int) -> sqlite3.Row:
    candidature = bd.candidature_par_id(c, candidature_id)
    if candidature is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Candidature inconnue.")
    return candidature


def en_reponse(c: sqlite3.Connection, candidature: sqlite3.Row, a_relancer: set[int]) -> dict:
    """Une candidature prête à envoyer : relance due ou non, et la relance rédigée qui attend d'être envoyée."""
    due = candidature["id"] in a_relancer
    brouillon = bd.relance_en_attente(c, candidature["id"]) if due else None
    if brouillon is not None:
        # Signature ajoutée ici : le texte est prêt à copier dans la messagerie
        brouillon = {**dict(brouillon), "corps": f"{brouillon['corps']}\n\n{lire_signature()}"}
    return {**dict(candidature), "a_relancer": due, "relance": brouillon}


@router.get("/candidatures")
def lister_candidatures() -> list[CandidatureSuivie]:
    """Toutes les candidatures, les plus récentes d'abord ; celles dont la relance est due sont marquées."""
    with ouvrir_base() as c:
        a_relancer = ids_a_relancer(c)
        return [en_reponse(c, x, a_relancer) for x in bd.candidatures(c)]


@router.patch("/candidatures/{candidature_id}")
def changer_statut(candidature_id: int, changement: ChangementStatut) -> CandidatureSuivie:
    """Nouveau statut choisi dans le tableau de la page Suivi : réponse reçue, refus, candidature close..."""
    with ouvrir_base() as c:
        candidature_ou_404(c, candidature_id)
        bd.changer_statut(c, candidature_id, changement.statut)
        return en_reponse(c, candidature_ou_404(c, candidature_id), ids_a_relancer(c))


@router.post("/candidatures/{candidature_id}/relance")
def rediger_relance(candidature_id: int) -> CandidatureSuivie:
    """« Rédiger la relance » (ou « Réécrire ») : Claude écrit la relance de cette candidature, en quelques secondes."""
    with ouvrir_base() as c:
        candidature_ou_404(c, candidature_id)
        # La ligne de candidatures_a_relancer : celle qu'attend relance.rediger_relance
        candidature = next((x for x in bd.candidatures_a_relancer(c) if x["id"] == candidature_id), None)
        if candidature is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Cette candidature n'est pas à relancer.")
        try:
            relance.rediger_relance(c, candidature)
        except ErreurLLM as erreur:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(erreur)) from erreur
        return en_reponse(c, candidature, {candidature_id})


@router.post("/candidatures/{candidature_id}/relance/envoi")
def marquer_relance_envoyee(candidature_id: int) -> CandidatureSuivie:
    """« Relance envoyée » : tu l'as envoyée depuis ta messagerie ; la suivante sera proposée 7 jours après."""
    with ouvrir_base() as c:
        candidature_ou_404(c, candidature_id)
        brouillon = bd.relance_en_attente(c, candidature_id)
        if brouillon is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Aucune relance rédigée pour cette candidature.")
        bd.marquer_relance_envoyee(c, brouillon["id"], candidature_id)
        return en_reponse(c, candidature_ou_404(c, candidature_id), ids_a_relancer(c))
