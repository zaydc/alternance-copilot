"""Qui contacter dans une entreprise : dirigeants, adresses publiées, adresses trouvées par Hunter ou Prospeo.

Les recherches nominatives coûtent des crédits (Hunter : 50 recherches par mois en gratuit, Prospeo : 100) : elles
ne partent que sur un clic, et leurs résultats sont gardés en base (src/destinataires/hunter.py). Lire les quotas
et le registre national est gratuit.
"""

import json
import sqlite3

import httpx
from fastapi import APIRouter, HTTPException, status

from api.base import ouvrir_base
from api.routes.preparations import SANS_PROFIL
from api.routes.redaction import claude_au_travail
from api.schemas import (
    AdresseCherchee,
    Contacts,
    FormatDomaine,
    Quotas,
    RechercheDomaine,
    RecherchePersonne,
    Recommandation,
)
from src import bd
from src.candidat.profil import profil_en_cache
from src.destinataires import contacts, hunter, prospeo

router = APIRouter(tags=["contacts"])


def lire_quotas() -> dict:
    """Crédits restants de chaque service ; None s'il n'est pas configuré (pas de clé) ou ne répond pas."""
    try:
        quota_hunter = hunter.quota()
    except (hunter.ErreurHunter, httpx.HTTPError):
        quota_hunter = None
    try:
        quota_prospeo = prospeo.quota()
    except (prospeo.ErreurProspeo, httpx.HTTPError):
        quota_prospeo = None
    return {"hunter": quota_hunter, "prospeo": quota_prospeo}


def entreprise_connue(c: sqlite3.Connection, entreprise_id: str) -> sqlite3.Row:
    entreprise = bd.entreprise_par_id(c, entreprise_id)
    if entreprise is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Entreprise inconnue.")
    return entreprise


def hunter_disponible(quotas: dict, credit: str) -> None:
    """Les recherches sur le domaine et les vérifications n'existent que chez Hunter."""
    if quotas["hunter"] is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Hunter n'est pas configuré : ajoute HUNTER_API_KEY dans .env.")
    if quotas["hunter"][credit] == 0:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Plus de {credit} Hunter ce mois-ci.")


@router.get("/quotas")
def quotas() -> Quotas:
    """Crédits restants ce mois-ci chez Hunter et Prospeo (les lire ne coûte rien)."""
    return lire_quotas()


@router.get("/entreprises/{entreprise_id}/contacts")
def lire_contacts(entreprise_id: str) -> Contacts:
    """Tout ce que l'on sait des personnes à contacter. Rien n'est payant ici : le registre national est gratuit,
    et les adresses trouvées viennent des recherches déjà faites."""
    with ouvrir_base() as c:
        entreprise = entreprise_connue(c, entreprise_id)
        emails = bd.emails_entreprise(c, entreprise_id)
        trouvees = hunter.resultats_connus(entreprise_id, c)
        recommandation = bd.recommandation_contact(c, entreprise_id)
    try:
        # Le registre liste aussi des sociétés (holding, commissaire aux comptes) : on ne garde que les personnes,
        # les seules dont on peut chercher l'adresse ou le profil LinkedIn
        personnes = [p for p in contacts.dirigeants(entreprise["siret"]) if p["prenoms"]]
        injoignable = False
    except httpx.HTTPError:
        personnes, injoignable = [], True
    publiees = json.loads(emails[0]["emails_publics"] or "[]") if emails else []
    site_web = emails[0]["site_web"] if emails else None
    motif = hunter.format_connu(entreprise_id)
    return {
        "dirigeants": [
            {"prenom": p["prenoms"].split(" ")[0], "nom": p["nom"], "qualite": p["qualite"] or "dirigeant"}
            for p in personnes
        ],
        "registre_injoignable": injoignable,
        "publiees": publiees,
        "trouvees": trouvees,
        # Une recommandation ne vaut que pour une adresse encore dans la liste
        "recommandation": {"email": recommandation["email"], "raison": recommandation["raison"]}
        if recommandation and recommandation["email"] in {t["email"] for t in trouvees}
        else None,
        "domaine": hunter.domaine(site_web, [p["adresse"] for p in publiees]),
        "format": hunter.format_lisible(motif) if motif else None,
        "annuaire": f"https://annuaire-entreprises.data.gouv.fr/etablissement/{entreprise['siret']}"
        if entreprise["siret"]
        else None,
        "telephone": entreprise["telephone"],
        "liens_linkedin": [
            {"libelle": x, "url": url} for x, url in contacts.liens_linkedin(entreprise["nom"], personnes)
        ],
    }


@router.post("/entreprises/{entreprise_id}/contacts/personne")
def chercher_personne(entreprise_id: str, recherche: RecherchePersonne) -> AdresseCherchee:
    """L'adresse d'une personne : par Hunter tant qu'il lui reste des recherches, sinon par Prospeo. Un crédit
    seulement si une adresse est trouvée ; une recherche déjà faite est relue en base, sans crédit."""
    with ouvrir_base() as c:
        entreprise_connue(c, entreprise_id)
    quotas_restants = lire_quotas()
    if quotas_restants["hunter"] and quotas_restants["hunter"]["recherches"] > 0:
        fournisseur, chercher = "Hunter", hunter.trouver_email
    elif quotas_restants["prospeo"] and quotas_restants["prospeo"]["credits"] > 0:
        fournisseur, chercher = "Prospeo", prospeo.trouver_email
    else:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Aucun crédit de recherche : ajoute une clé Hunter ou Prospeo, ou attends le mois prochain.",
        )
    try:
        trouvee = chercher(entreprise_id, recherche.domaine, recherche.prenom, recherche.nom)
    except (hunter.ErreurHunter, prospeo.ErreurProspeo) as erreur:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(erreur)) from erreur
    return {"adresse": trouvee["email"] if trouvee else None, "fournisseur": fournisseur}


@router.post("/entreprises/{entreprise_id}/contacts/domaine")
def chercher_domaine(entreprise_id: str, recherche: RechercheDomaine) -> FormatDomaine:
    """Toutes les adresses connues de Hunter pour ce domaine, et le format habituel des adresses (1 crédit)."""
    with ouvrir_base() as c:
        entreprise_connue(c, entreprise_id)
    hunter_disponible(lire_quotas(), "recherches")
    try:
        resultat = hunter.adresses_du_domaine(entreprise_id, recherche.domaine)
    except hunter.ErreurHunter as erreur:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(erreur)) from erreur
    motif = resultat.get("pattern")
    return {"format": hunter.format_lisible(motif) if motif else None, "adresses": len(resultat.get("emails", []))}


@router.post("/entreprises/{entreprise_id}/contacts/deduction")
def deduire(entreprise_id: str, recherche: RecherchePersonne) -> AdresseCherchee:
    """Le format connu de l'entreprise appliqué à un nom (« prenom.nom@… »), puis vérifié : une vérification, pas de
    recherche. L'adresse est gardée même invalide, pour ne pas la vérifier deux fois ; la page prévient."""
    with ouvrir_base() as c:
        entreprise_connue(c, entreprise_id)
    motif = hunter.format_connu(entreprise_id)
    if motif is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Format des adresses inconnu : cherche d'abord sur tout le domaine."
        )
    hunter_disponible(lire_quotas(), "verifications")
    adresse = hunter.construire_adresse(motif, recherche.prenom, recherche.nom, recherche.domaine)
    try:
        resultat = hunter.verifier_et_retenir(entreprise_id, adresse, recherche.prenom, recherche.nom)
    except hunter.ErreurHunter as erreur:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(erreur)) from erreur
    return {"adresse": adresse, "fournisseur": "Hunter", "statut": resultat["verification"]["status"]}


@router.post("/entreprises/{entreprise_id}/contacts/recommandation")
def recommander(entreprise_id: str) -> Recommandation:
    """« Qui contacter en priorité ? » : Claude compare les adresses trouvées (effort bas, sur le quota)."""
    with ouvrir_base() as c:
        entreprise_connue(c, entreprise_id)
        trouvees = hunter.resultats_connus(entreprise_id, c)
    if not profil_en_cache():
        raise HTTPException(status.HTTP_409_CONFLICT, SANS_PROFIL)
    if len(trouvees) < 2:
        raise HTTPException(status.HTTP_409_CONFLICT, "Il faut au moins deux adresses trouvées pour les comparer.")
    # Le même verrou que la lettre et le CV : Claude ne fait qu'une chose à la fois
    with claude_au_travail():
        choix = hunter.recommander_contact(trouvees, entreprise_id)
    with ouvrir_base() as c:
        bd.enregistrer_recommandation(c, entreprise_id, choix.email, choix.raison)
    return {"email": choix.email, "raison": choix.raison}
