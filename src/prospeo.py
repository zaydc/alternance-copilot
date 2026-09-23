"""Prospeo : relais de Hunter.io quand ses recherches du mois sont épuisées (100 crédits par mois en gratuit).

Une recherche ne coûte un crédit que si une adresse vérifiée est trouvée. Le résultat est rangé dans le même cache
que Hunter, au même format : l'adresse apparaît avec les autres et reçoit la même mention RGPD (article 14).
Minimisation : on ne garde que l'adresse, le nom et le poste (ni profil LinkedIn ni parcours).
"""

import os
from contextlib import closing

import httpx

from src import stockage

API_PROSPEO = "https://api.prospeo.io"


class ErreurProspeo(RuntimeError):
    pass


def _cle() -> str:
    cle = os.environ.get("PROSPEO_API_KEY")
    if not cle:
        raise ErreurProspeo("Aucune clé Prospeo : ajoute PROSPEO_API_KEY dans .env")
    return cle


def quota() -> dict:
    """Crédits restants (gratuit, non décompté)."""
    reponse = httpx.get(f"{API_PROSPEO}/account-information", headers={"X-KEY": _cle()}, timeout=30)
    corps = reponse.json()
    if reponse.status_code != 200 or corps.get("error"):
        raise ErreurProspeo(f"Prospeo ({reponse.status_code}) : {corps.get('error_code', reponse.text[:200])}")
    return {"credits": corps["response"]["remaining_credits"]}


def trouver_email(entreprise_id: str, domaine_entreprise: str, prenom: str, nom: str) -> dict | None:
    """Adresse vérifiée de cette personne (1 crédit si trouvée, gratuit sinon), au format d'un résultat Hunter."""
    cle_cache = f"{entreprise_id}|prospeo|{domaine_entreprise}|{prenom}|{nom}".lower()
    with closing(stockage.connecter()) as connexion:
        garde = stockage.hunter_en_cache(connexion, cle_cache)
        if garde is not None:
            return garde if garde.get("email") else None
        reponse = httpx.post(f"{API_PROSPEO}/enrich-person", headers={"X-KEY": _cle()}, timeout=60, json={
            "only_verified_email": True,
            "data": {"first_name": prenom, "last_name": nom, "company_website": domaine_entreprise},
        })
        if reponse.status_code == 429:
            raise ErreurProspeo("Prospeo limite les appels rapprochés : réessaie dans quelques secondes.")
        corps = reponse.json()
        if corps.get("error_code") == "NO_MATCH":
            resultat = {}
        elif reponse.status_code != 200 or corps.get("error"):
            raise ErreurProspeo(f"Prospeo ({reponse.status_code}) : {corps.get('error_code', reponse.text[:200])}")
        else:
            personne = corps["person"]
            adresse = (personne.get("email") or {}).get("email")
            resultat = {
                "email": adresse, "score": 100, "first_name": personne.get("first_name") or prenom,
                "last_name": personne.get("last_name") or nom, "position": personne.get("current_job_title") or "",
                "verification": {"status": "valid"}, "sources": [],
            } if adresse else {}
        stockage.enregistrer_hunter(connexion, cle_cache, resultat)
    return resultat or None
