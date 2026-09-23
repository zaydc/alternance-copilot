"""Annuaire officiel des entreprises (API « Recherche d'entreprises ») : entreprises du numérique de 50 salariés
et plus, qui recrutent souvent des alternants sans publier d'offre.

La bonne alternance n'en renvoie qu'une trentaine dans la zone de recherche, l'annuaire plus d'un millier.
La liste change peu et son téléchargement complet prend environ une minute (55 pages de 25) : elle est gardée
une semaine en cache.
"""

import json
import time
from datetime import datetime, timedelta, timezone

import httpx

from src import stockage
from src.contacts import API_ENTREPRISES

CHEMIN_CACHE = stockage.CHEMIN_BASE.parent / "annuaire_entreprises.json"
DUREE_CACHE = timedelta(days=7)
ESSAIS_MAX = 5  # l'API limite à 7 requêtes par seconde : on attend en cas de refus (429)

SECTEURS = {
    "62.01Z": "Programmation informatique",
    "62.02A": "Conseil en systèmes et logiciels informatiques",
    "62.03Z": "Gestion d'installations informatiques",
    "62.09Z": "Autres activités informatiques",
    "58.29A": "Édition de logiciels système et de réseau",
    "58.29B": "Édition de logiciels outils de développement et de langages",
    "58.29C": "Édition de logiciels applicatifs",
    "63.11Z": "Traitement de données, hébergement et activités connexes",
}
# Tranches d'effectif INSEE de 50 salariés et plus, au format de La bonne alternance
TRANCHES = {"21": "50-99", "22": "100-199", "31": "200-249", "32": "250-499", "41": "500-999",
            "42": "1000-1999", "51": "2000-4999", "52": "5000-9999", "53": "10000+"}


def _coordonnees(etablissement: dict) -> tuple[float, float] | None:
    try:  # « [NON-DIFFUSIBLE] » pour les établissements protégés
        return float(etablissement["latitude"]), float(etablissement["longitude"])
    except (TypeError, ValueError):
        return None


def _compacter(brute: dict) -> dict:
    """Ne garde que l'utile, dont les établissements ouverts et situés de la zone (10 au plus par entreprise)."""
    etablissements = []
    for etablissement in brute.get("matching_etablissements") or []:
        if etablissement.get("etat_administratif") == "A" and (coordonnees := _coordonnees(etablissement)):
            etablissements.append({"siret": etablissement["siret"], "adresse": etablissement["adresse"],
                                   "commune": etablissement["libelle_commune"],
                                   "latitude": coordonnees[0], "longitude": coordonnees[1]})
    return {"siren": brute["siren"], "nom": brute.get("nom_raison_sociale") or brute["nom_complet"],
            "categorie": brute.get("categorie_entreprise"), "tranche": brute.get("tranche_effectif_salarie"),
            "naf": brute.get("activite_principale"), "etablissements": etablissements}


def _telecharger(departements: list[str]) -> list[dict]:
    parametres = {"activite_principale": ",".join(SECTEURS), "departement": ",".join(departements),
                  "tranche_effectif_salarie": ",".join(TRANCHES), "etat_administratif": "A", "per_page": 25}
    entreprises, page, essais = [], 1, 0
    while True:
        reponse = httpx.get(API_ENTREPRISES, params={**parametres, "page": page}, timeout=30)
        if reponse.status_code == 429 and essais < ESSAIS_MAX:
            essais += 1
            time.sleep(1)
            continue
        reponse.raise_for_status()
        donnees = reponse.json()
        entreprises += [_compacter(brute) for brute in donnees["results"]]
        if page >= donnees["total_pages"]:
            return entreprises
        page, essais = page + 1, 0


def entreprises(departements: list[str]) -> list[dict]:
    """Entreprises du numérique de 50 salariés et plus ayant un établissement dans ces départements."""
    recherche = {"secteurs": list(SECTEURS), "tranches": list(TRANCHES), "departements": departements}
    if CHEMIN_CACHE.exists():
        cache = json.loads(CHEMIN_CACHE.read_text(encoding="utf-8"))
        age = datetime.now(timezone.utc) - datetime.fromisoformat(cache["date"])
        if cache["recherche"] == recherche and age < DUREE_CACHE:
            return cache["entreprises"]
    liste = _telecharger(departements)
    CHEMIN_CACHE.parent.mkdir(parents=True, exist_ok=True)
    CHEMIN_CACHE.write_text(json.dumps({"date": stockage.maintenant(), "recherche": recherche, "entreprises": liste},
                                       ensure_ascii=False), encoding="utf-8")
    return liste
