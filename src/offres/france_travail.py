"""API « Offres d'emploi v2 » de France Travail : offres d'alternance absentes de La bonne alternance.

Identifiants : application créée sur francetravail.io, avec l'API « Offres d'emploi v2 » rattachée
(sans API rattachée, le serveur répond « invalid_client »).
"""

import os
import time

import httpx

URL_JETON = "https://entreprise.francetravail.fr/connexion/oauth2/access_token"
API_OFFRES = "https://api.francetravail.io/partenaire/offresdemploi/v2/offres/search"
API_COMMUNES = "https://geo.api.gouv.fr/communes"

# E2 = contrat d'apprentissage, FS = contrat de professionnalisation.
# Le paramètre « alternance » existe mais l'API l'ignore : elle renvoie alors surtout des CDI.
NATURES_ALTERNANCE = "E2,FS"
TAILLE_PAGE = 150  # maximum accepté par requête
DEBUT_MAX = 1000   # l'API refuse une page qui commence au-delà
ESSAIS = 3         # constaté en septembre 2026 : le serveur ne répond parfois pas le matin, puis répond à nouveau


def _requete(methode: str, url: str, **options) -> httpx.Response:
    """Requête réessayée quand le serveur ne répond pas (coupure passagère), avec 15 s d'attente entre deux essais."""
    for essai in range(ESSAIS):
        try:
            return httpx.request(methode, url, **options)
        except httpx.TransportError:
            if essai == ESSAIS - 1:
                raise
            time.sleep(15)


def configure() -> bool:
    return bool(os.environ.get("FRANCE_TRAVAIL_CLIENT_ID") and os.environ.get("FRANCE_TRAVAIL_CLIENT_SECRET"))


def jeton() -> str:
    reponse = _requete("POST", URL_JETON, params={"realm": "/partenaire"}, timeout=30, data={
        "grant_type": "client_credentials",
        "client_id": os.environ["FRANCE_TRAVAIL_CLIENT_ID"],
        "client_secret": os.environ["FRANCE_TRAVAIL_CLIENT_SECRET"],
        "scope": "api_offresdemploiv2 o2dsoffre",
    })
    reponse.raise_for_status()
    return reponse.json()["access_token"]


def centre_commune(code_insee: str) -> tuple[float, float] | None:
    """(latitude, longitude) du centre de la commune ou de l'arrondissement (API Géo, sans clé)."""
    reponse = httpx.get(f"{API_COMMUNES}/{code_insee}", timeout=30,
                        params={"fields": "centre", "type": "commune-actuelle,arrondissement-municipal"})
    if reponse.status_code == 404:
        return None
    reponse.raise_for_status()
    longitude, latitude = reponse.json()["centre"]["coordinates"]
    return latitude, longitude


def localiser(offres: list[dict]) -> list[dict]:
    """Complète les coordonnées manquantes (environ la moitié des offres) ; écarte les offres impossibles à situer."""
    centres: dict[str, tuple[float, float] | None] = {}
    situees = []
    for offre in offres:
        lieu = offre["lieuTravail"]
        if lieu.get("latitude") is None and (commune := lieu.get("commune")):
            if commune not in centres:
                centres[commune] = centre_commune(commune)
            if centres[commune]:
                lieu["latitude"], lieu["longitude"] = centres[commune]
        if lieu.get("latitude") is not None:
            situees.append(offre)
    return situees


def rechercher(departements: list[str], codes_rome: list[str]) -> list[dict]:
    """Offres d'alternance brutes, toutes pages confondues, avec coordonnées."""
    entetes = {"Authorization": f"Bearer {jeton()}", "Accept": "application/json"}
    parametres = {"departement": ",".join(departements), "codeROME": ",".join(codes_rome),
                  "natureContrat": NATURES_ALTERNANCE}
    offres = []
    debut = 0
    while debut <= DEBUT_MAX:
        reponse = _requete("GET", API_OFFRES, headers=entetes, timeout=60,
                            params={**parametres, "range": f"{debut}-{debut + TAILLE_PAGE - 1}"})
        reponse.raise_for_status()
        if reponse.status_code == 204:  # aucune offre
            break
        offres += reponse.json()["resultats"]
        total = int(reponse.headers["Content-Range"].rsplit("/", 1)[1])  # « offres 0-149/802 »
        debut += TAILLE_PAGE
        if debut >= total:
            break
    return localiser(offres)
