"""Offres d'alternance de sites d'emploi sans API officielle : Welcome to the Jungle, Apec, JobTeaser et le portail
de l'emploi public (Choisir le service public).

Chaque site est interrogé comme le fait sa propre page de recherche : sans compte, à faible cadence (une pause entre
deux requêtes), en ne lisant que ce que son robots.txt autorise. Les fonctions renvoient les offres sous une forme
commune ; collecte.py les nettoie, calcule la distance, garde les métiers de l'informatique, écarte écoles et doublons.

Ces points d'accès ne sont pas documentés et peuvent changer du jour au lendemain : chaque site reste une source
d'appoint, que la collecte saute s'il ne répond plus comme prévu.

Forme commune : {id, source, titre, entreprise, description, adresse, latitude, longitude, date_publication (ISO ou
None), duree_mois, teletravail, niveau_diplome, url_candidature}
"""

import json
import re
import time
from datetime import datetime

import httpx
from bs4 import BeautifulSoup

# On se présente pour ce qu'on est (les trois sites l'acceptent) plutôt que de se faire passer pour un navigateur
ENTETES = {"User-Agent": "AlternanceCopilot/1.0 (outil personnel de recherche d'alternance)",
           "Accept-Language": "fr-FR,fr;q=0.9"}
# « apprentissage automatique » (machine learning) n'est pas une alternance
ALTERNANCE = re.compile(r"alternan|apprenti(?!ssage (?:automatique|profond|statistique|par renforcement))", re.IGNORECASE)
API_COMMUNES = "https://geo.api.gouv.fr/communes"
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
        "décembre"]


def date_iso(valeur: str | None) -> str | None:
    """Date au format ISO que SQLite comprend : l'Apec écrit « …+0000 », que julianday() ne sait pas lire."""
    if not valeur:
        return None
    try:
        return datetime.fromisoformat(valeur).isoformat(timespec="seconds")
    except ValueError:
        return None


def date_en_francais(texte: str) -> str | None:
    """« 27 juillet 2026 » → « 2026-07-27 »."""
    trouve = re.search(r"(\d{1,2})(?:er)?\s+(" + "|".join(MOIS) + r")\s+(\d{4})", texte, re.IGNORECASE)
    if not trouve:
        return None
    jour, mois, annee = int(trouve.group(1)), MOIS.index(trouve.group(2).lower()) + 1, int(trouve.group(3))
    return f"{annee:04d}-{mois:02d}-{jour:02d}"


_centres: dict[str, tuple[float, float] | None] = {}


def centre_ville(nom: str) -> tuple[float, float] | None:
    """(latitude, longitude) de la commune la plus peuplée portant ce nom (API Géo, sans clé), mémorisé."""
    nom = re.sub(r"\s+\d+(er|e|ème)\b.*$", "", nom.split(",")[0]).strip()  # « Paris 15e, France » → « Paris »
    if nom not in _centres:
        reponse = httpx.get(API_COMMUNES, params={"nom": nom, "fields": "centre", "boost": "population", "limit": 1},
                            timeout=30)
        communes = reponse.json() if reponse.status_code == 200 else []
        _centres[nom] = (communes[0]["centre"]["coordinates"][1], communes[0]["centre"]["coordinates"][0]) \
            if communes and communes[0].get("centre") else None
    return _centres[nom]


# ---------------------------------------------------------------- Welcome to the Jungle

# Le site interroge un index Algolia depuis le navigateur de chaque visiteur, avec une clé de recherche publique
# (lecture seule) : on fait la même requête, qui renvoie du JSON plutôt qu'une page à décortiquer
WTTJ_INDEX = "https://csekhvms53-dsn.algolia.net/1/indexes/wk_cms_jobs_production/query"
WTTJ_ENTETES = {"x-algolia-application-id": "CSEKHVMS53", "x-algolia-api-key": "4bd8f6215d0cc52b26430765769e65a0",
                "referer": "https://www.welcometothejungle.com/"}
WTTJ_RECHERCHES = ["developpeur", "developpement web", "full stack", "logiciel", "data", "python", "devops",
                   "intelligence artificielle"]
WTTJ_PAGES = 3  # 50 offres par page


def welcome_to_the_jungle(latitude: float, longitude: float, rayon_km: int) -> list[dict]:
    offres: dict[str, dict] = {}
    for recherche in WTTJ_RECHERCHES:
        for page in range(WTTJ_PAGES):
            parametres = httpx.QueryParams({
                "query": recherche, "hitsPerPage": 50, "page": page, "filters": "contract_type:APPRENTICESHIP",
                "aroundLatLng": f"{latitude},{longitude}", "aroundRadius": rayon_km * 1000})
            reponse = httpx.post(WTTJ_INDEX, headers=WTTJ_ENTETES, timeout=30,
                                 content=json.dumps({"params": str(parametres)}))
            reponse.raise_for_status()
            resultat = reponse.json()
            for brute in resultat["hits"]:
                # Une offre rediffusée sur un site carrières en marque blanche n'a pas d'adresse devinable
                organisation = brute.get("organization") or {}
                if (brute.get("website") or {}).get("reference") != "wttj_fr" or not organisation.get("slug"):
                    continue
                reference = brute.get("reference") or brute["objectID"]  # même offre, plusieurs publications
                position = (brute.get("_geoloc") or [{}])[0]
                bureau = brute.get("office") or {}
                offres.setdefault(reference, {
                    "id": f"wttj-{reference}",
                    "source": "Welcome to the Jungle",
                    "titre": brute["name"],
                    "entreprise": organisation.get("name") or "",
                    # L'index ne contient pas le texte complet de l'offre : profil recherché et présentation
                    "description": "\n\n".join(x for x in [brute.get("profile"),
                                                          (organisation.get("descriptions") or {}).get("fr")] if x),
                    "adresse": ", ".join(x for x in [bureau.get("city"), bureau.get("district")] if x),
                    "latitude": position.get("lat"),
                    "longitude": position.get("lng"),
                    "date_publication": date_iso(brute.get("published_at")),
                    "duree_mois": brute.get("contract_duration_maximum") or brute.get("contract_duration_minimum"),
                    "teletravail": brute.get("remote"),
                    "niveau_diplome": brute.get("education_level") or "",
                    "url_candidature": f"https://www.welcometothejungle.com/fr/companies/{organisation['slug']}"
                                       f"/jobs/{brute['slug']}",
                })
            time.sleep(1)
            if page + 1 >= resultat.get("nbPages", 0):
                break
    return [o for o in offres.values() if o["latitude"] is not None]


# ---------------------------------------------------------------- Apec

# Service JSON du moteur de recherche du site, sans authentification. Pas de filtre de distance : on lit toutes les
# offres en apprentissage de France (quelques centaines), la distance est calculée ensuite
APEC_RECHERCHE = "https://www.apec.fr/cms/webservices/rechercheOffre"
APEC_APPRENTISSAGE = 20053  # identifiant du contrat d'apprentissage dans les filtres du site
APEC_PAGES_MAX = 10


def apec() -> list[dict]:
    brutes, total = [], None
    while (total is None or len(brutes) < total) and len(brutes) < APEC_PAGES_MAX * 100:
        reponse = httpx.post(APEC_RECHERCHE, timeout=30, headers={
            **ENTETES, "Accept": "application/json", "Referer": "https://www.apec.fr/candidat/recherche-emploi.html"},
            json={"typesContrat": [APEC_APPRENTISSAGE], "sorts": [{"type": "DATE", "direction": "DESCENDING"}],
                  "pagination": {"range": 100, "startIndex": len(brutes)}, "activeFiltre": True})
        reponse.raise_for_status()
        resultat = reponse.json()
        total, lot = resultat.get("totalCount") or 0, resultat.get("resultats") or []
        if not lot:
            break
        brutes += lot
        time.sleep(0.5)
    return [{
        "id": f"apec-{brute['numeroOffre']}",
        "source": "Apec",
        "titre": brute.get("intitule") or "",
        "entreprise": brute.get("nomCommercial") or "",
        "description": brute.get("texteOffre") or "",  # résumé d'environ 280 caractères : le texte complet exige un compte
        "adresse": brute.get("lieuTexte") or "",
        "latitude": float(brute["latitude"]),
        "longitude": float(brute["longitude"]),
        "date_publication": date_iso(brute.get("datePublication")),
        "duree_mois": brute.get("contractDuration"),
        "teletravail": None,
        "niveau_diplome": "",
        "url_candidature": f"https://www.apec.fr/candidat/recherche-emploi.html/emploi/detail-offre/{brute['numeroOffre']}",
    } for brute in brutes if brute.get("latitude") and brute.get("longitude")]


# ---------------------------------------------------------------- JobTeaser

# Le robots.txt n'autorise que les pages de recherche à chemin fixe (une par thème et par ville), pas la liste à
# paramètres. Les fiches détaillées sont protégées contre les robots : les offres arrivent sans description, et sans
# date (la date de première apparition en tient lieu, voir bd.filtre_age)
JOBTEASER = "https://www.jobteaser.com"
JOBTEASER_PAGES = ["alternance-informatique-paris", "alternance-web-paris", "alternance-data-paris",
                   "alternance-gestion-projet-it-paris"]


def jobteaser() -> list[dict]:
    offres: dict[str, dict] = {}
    for page in JOBTEASER_PAGES:
        reponse = httpx.get(f"{JOBTEASER}/fr/job-search/{page}", headers=ENTETES, timeout=30, follow_redirects=True)
        if reponse.status_code != 200:
            continue  # thème sans assez d'offres : la page n'existe pas ce jour-là
        for carte in BeautifulSoup(reponse.text, "html.parser").select('[data-testid="jobad-card"]'):
            lien = carte.select_one('a[href^="/fr/job-offers/"]')
            identifiant = re.search(r"/fr/job-offers/([0-9a-f-]{36})", lien.get("href") or "") if lien else None

            def champ(nom: str) -> str:
                # B023 sans objet : champ() n'est appelée que dans ce même tour de boucle
                element = carte.select_one(f'[data-testid="jobad-card-{nom}"]')  # noqa: B023
                return element.get_text(" ", strip=True) if element else ""

            contrat, lieu = champ("contract"), champ("location")
            if not identifiant or not re.search(r"alternance|apprentissage", contrat, re.IGNORECASE):
                continue
            centre = centre_ville(lieu) if lieu else None
            if centre is None:
                continue
            duree = re.findall(r"(\d+)\s*mois", contrat)
            offres.setdefault(identifiant.group(1), {
                "id": f"jobteaser-{identifiant.group(1)}",
                "source": "JobTeaser",
                "titre": lien.get_text(" ", strip=True),
                "entreprise": champ("company-name"),
                "description": "",
                "adresse": lieu,
                "latitude": centre[0],
                "longitude": centre[1],
                "date_publication": None,
                "duree_mois": int(duree[-1]) if duree else None,
                "teletravail": None,
                "niveau_diplome": "",
                "url_candidature": JOBTEASER + lien["href"].split("?")[0],
            })
        time.sleep(1.5)
    return list(offres.values())


# ---------------------------------------------------------------- Emploi public

# Portail des offres de la fonction publique (ministères, collectivités, établissements). Pas d'API ni de filtre de
# contrat : recherche par mots-clés, puis on ne garde que les alternances des départements visés. Les pages de liste
# pèsent plus de 4 Mo : peu de pages, une pause entre chacune
EMPLOI_PUBLIC = "https://choisirleservicepublic.gouv.fr"
EMPLOI_PUBLIC_RECHERCHES = ["alternance informatique", "apprentissage informatique", "alternance developpeur"]
EMPLOI_PUBLIC_PAGES = 2  # 20 offres par page
# Les offres ne sont situées qu'au département : distance comptée depuis sa préfecture
PREFECTURES = {"75": (48.8566, 2.3522), "77": (48.5421, 2.6554), "78": (48.8049, 2.1204), "91": (48.6290, 2.4410),
               "92": (48.8924, 2.2069), "93": (48.9073, 2.4395), "94": (48.7904, 2.4556), "95": (49.0364, 2.0761)}


def _fiche_emploi_public(url: str) -> str:
    """Texte de l'annonce (missions, profil, adresse de candidature), lu sur sa fiche."""
    reponse = httpx.get(url, headers=ENTETES, timeout=45, follow_redirects=True)
    if reponse.status_code != 200:
        return ""
    page = BeautifulSoup(reponse.text, "html.parser")
    for inutile in page(["script", "style", "nav", "header", "footer", "form"]):
        inutile.decompose()
    corps = page.select_one("main") or page.body
    return re.sub(r"[ \t]+", " ", corps.get_text("\n", strip=True))[:6000] if corps else ""


def emploi_public(departements: list[str]) -> list[dict]:
    offres: dict[str, dict] = {}
    for recherche in EMPLOI_PUBLIC_RECHERCHES:
        for numero in range(1, EMPLOI_PUBLIC_PAGES + 1):
            chemin = f"/nos-offres/filtres/mot-cles/{recherche.replace(' ', '%20')}/" + (f"page/{numero}/" if numero > 1 else "")
            reponse = httpx.get(EMPLOI_PUBLIC + chemin, headers=ENTETES, timeout=60, follow_redirects=True)
            if reponse.status_code != 200:
                break
            liens = BeautifulSoup(reponse.text, "html.parser").select('a[href*="/offre-emploi/"]')
            for lien in liens:
                url = lien["href"]
                bloc = lien.find_parent(["article", "li"]) or lien.parent
                texte = re.sub(r"\s+", " ", bloc.get_text(" ", strip=True))
                departement = re.search(r"Localisation\s*:\s*[^()]*\((\w{2,3})\)", texte)
                if url in offres or not departement or departement.group(1) not in departements:
                    continue
                titre = re.split(r"\s(?:Num[ée]rique|Localisation)\s", texte)[0].strip()
                if not ALTERNANCE.search(titre):
                    continue  # le portail mélange postes permanents et alternances, sans filtre de contrat
                employeur = re.search(r"Employeur\s*:\s*(.+?)\s+(?:En ligne|Ajouter|$)", texte)
                offres[url] = {
                    "id": "sp-" + url.rstrip("/").rsplit("/", 1)[-1][-60:],
                    "source": "Choisir le service public",
                    "titre": titre,
                    "entreprise": employeur.group(1) if employeur else "",
                    "description": "",
                    "adresse": re.search(r"Localisation\s*:\s*([^()]*\(\w{2,3}\))", texte).group(1).strip(),
                    "latitude": PREFECTURES.get(departement.group(1), (None, None))[0],
                    "longitude": PREFECTURES.get(departement.group(1), (None, None))[1],
                    "date_publication": date_en_francais(texte),
                    "duree_mois": None,
                    "teletravail": None,
                    "niveau_diplome": "",
                    "url_candidature": url,
                }
            time.sleep(2)
            if len(liens) < 20:
                break
    for offre in offres.values():  # une fiche par offre retenue seulement : c'est elle qui porte le texte
        offre["description"] = _fiche_emploi_public(offre["url_candidature"])
        time.sleep(1)
    return [o for o in offres.values() if o["latitude"] is not None]


SITES = {
    "Welcome to the Jungle": lambda zone: welcome_to_the_jungle(zone["latitude"], zone["longitude"], zone["rayon_km"]),
    "Apec": lambda zone: apec(),
    "JobTeaser": lambda zone: jobteaser(),
    "Choisir le service public": lambda zone: emploi_public(zone["departements"]),
}
