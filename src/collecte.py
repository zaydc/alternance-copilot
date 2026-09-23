"""Collecte des offres d'alternance via l'API La bonne alternance, complétée par l'API France Travail et quatre
sites d'emploi (Welcome to the Jungle, Apec, JobTeaser, Choisir le service public).

1. rechercher() appelle l'API La bonne alternance avec les filtres de recherche.
2. nettoyer_offre() / nettoyer_entreprise() transforment les résultats bruts en dictionnaires plats.
3. offres_france_travail() ajoute les offres France Travail que La bonne alternance n'a pas déjà renvoyées,
   offres_sites_emploi() celles des sites d'emploi (métiers de l'informatique seulement, sans doublons),
   entreprises_annuaire() les entreprises du numérique de 50 salariés et plus de l'annuaire officiel.
4. collecter() enregistre le tout dans SQLite.

Lancement (depuis la racine du projet) :
    .venv\\Scripts\\python.exe -m src.collecte
"""

import html
import math
import os
import re
import sys
import unicodedata
from contextlib import closing
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv

from src import annuaire, france_travail, sites_emploi, stockage

API_LBA = "https://api.apprentissage.beta.gouv.fr/api"

# Centre de la recherche : Vigneux-sur-Seine (91270)
LATITUDE_CENTRE = 48.7021
LONGITUDE_CENTRE = 2.4274
RAYON_KM = 30
DEPARTEMENTS = ["75", "91", "92", "93", "94"]
# ROME 4.0 : dev fullstack, dev logiciel, data, chef de projet IT, support/systèmes, admin SI
# + codes détaillés apparus en septembre 2026, où sont désormais classées la plupart des offres de dev, data et IA :
# dev web (M1855), dev logiciel (M1861), IA (M1889), BI (M1851), chef de projet études et dev (M1853),
# ingénieur d'étude (M1818), ingénieur informaticien (M1841), architecte base de données (M1868)
CODES_ROME_OFFRES = ["M1827", "M1821", "M1811", "M1806", "M1802", "M1822",
                     "M1855", "M1861", "M1889", "M1851", "M1853", "M1818", "M1841", "M1868"]
# Pour les entreprises, le code dev seul ramène des ESN / éditeurs (les autres codes ramènent banques et comptables)
CODES_ROME_ENTREPRISES = ["M1827"]
# France Travail classe encore beaucoup d'offres avec les codes ROME v3 : dev (M1805), exploitation (M1810), admin SI (M1801)
CODES_ROME_FRANCE_TRAVAIL = CODES_ROME_OFFRES + ["M1805", "M1810", "M1801"]

# Organismes de formation (écoles, CFA) qui publient des offres pour recruter des étudiants dans leurs formations
NOM_ORGANISME_FORMATION = re.compile(
    r"\b(cfa|iscod|ifcv|scholia|inatec|aureis|studi|openclassrooms|ipssi|esgi|epsi|gotolearn|pigier"
    r"|ironhack|simplon|holberton|jedha|datascientest|le wagon|o'?clock|formafrance"
    r"|[ée]cole|school|formations?|academy|acad[ée]mie|apprentissage)\b",
    re.IGNORECASE,
)
# « Rejoins notre école », « (Apprenant Bac+2) » : une école qui cherche des étudiants, pas une entreprise
TITRE_RECRUTEMENT_ETUDIANTS = re.compile(
    r"\b(rejoins|rejoignez|int[èe]gre|int[ée]grez)\s+(notre|nos)\s+([ée]coles?|formations?|campus|programmes?)\b"
    r"|\bapprenants?\b",
    re.IGNORECASE,
)
# Les sites d'emploi n'ont pas de codes ROME : on ne garde que les intitulés des métiers visés (développement, data,
# IA, systèmes d'information), comme les codes ROME demandés à La bonne alternance et France Travail
METIER_INFORMATIQUE = re.compile(
    r"d[ée]velopp|developer|\bdev\b|logiciel|software|full.?stack|back.?end|front.?end|\bweb\b|data|donn[ée]es"
    r"|\bia\b|intelligence artificielle|machine learning|informati|syst[èe]mes? d'information|(?-i:\bSI\b)|devops"
    r"|cloud|python|java|php|\.net|react|angular|applicati",
    re.IGNORECASE,
)
# « Business Developer », « Assistant développement RH », « Dev commercial » : le mot y est, pas le métier
METIER_HORS_CIBLE = re.compile(
    r"business|commercia|\brh\b|ressources humaines|vente|marketing|comptab|juridique|bid manager|post.?doc",
    re.IGNORECASE,
)


def texte_propre(valeur: str | None) -> str:
    """Convertit un texte HTML de l'API en texte brut lisible."""
    if not valeur:
        return ""
    # Les fins de blocs HTML deviennent des retours à la ligne, pour garder la structure
    texte = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>", "\n", valeur, flags=re.IGNORECASE)
    texte = re.sub(r"<li[^>]*>", "- ", texte, flags=re.IGNORECASE)
    texte = re.sub(r"<[^>]+>", "", texte)  # supprime les balises restantes
    texte = html.unescape(texte)  # &amp; -> &, &eacute; -> é
    lignes = (re.sub(r"\s+", " ", ligne).strip() for ligne in texte.splitlines())
    return "\n".join(ligne for ligne in lignes if ligne)  # espaces normalisés, lignes vides retirées


def distance_km(latitude: float, longitude: float) -> float:
    """Distance à vol d'oiseau depuis le centre de recherche (formule de Haversine)."""
    rayon_terre = 6371
    phi1, phi2 = math.radians(LATITUDE_CENTRE), math.radians(latitude)
    delta_phi = math.radians(latitude - LATITUDE_CENTRE)
    delta_lambda = math.radians(longitude - LONGITUDE_CENTRE)
    a = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    return round(2 * rayon_terre * math.asin(math.sqrt(a)), 1)


def motif_exclusion(nom: str | None, titre: str = "", deleguee: bool = False) -> str | None:
    """Raison d'écarter une offre ou une entreprise d'organisme de formation, None sinon.

    Pas de recherche de « CFA » dans la description : les vraies entreprises le mentionnent aussi.
    """
    if deleguee:
        return "offre gérée par un organisme de formation pour le compte d'une entreprise"
    if nom and (trouve := NOM_ORGANISME_FORMATION.search(nom)):
        return f"organisme de formation (« {trouve.group(0)} » dans le nom)"
    if titre and TITRE_RECRUTEMENT_ETUDIANTS.search(titre):
        return "recrutement d'étudiants pour une formation"
    return None


def nettoyer_offre(brute: dict) -> dict:
    """Ne garde que les champs utiles au matching, à l'affichage et à la candidature."""
    lieu = brute["workplace"]["location"]
    longitude, latitude = lieu["geopoint"]["coordinates"]
    offre = brute["offer"]
    contrat = brute["contract"]
    diplome = offre.get("target_diploma") or {}

    return {
        "id": brute["identifier"]["id"],
        "source": brute["identifier"]["partner_label"],
        "titre": texte_propre(offre["title"]),
        "entreprise": texte_propre(brute["workplace"]["name"]),
        "description_entreprise": texte_propre(brute["workplace"]["description"]),
        "adresse": lieu.get("address") or "",
        "latitude": latitude,
        "longitude": longitude,
        "distance_km": distance_km(latitude, longitude),
        "description": texte_propre(offre["description"]),
        "codes_rome": offre["rome_codes"],
        "niveau_diplome": diplome.get("label", ""),
        "types_contrat": contrat["type"],
        "debut_contrat": contrat["start"],
        "duree_mois": contrat["duration"],
        "teletravail": contrat["remote"],
        "date_publication": offre["publication"]["creation"],
        "date_expiration": offre["publication"]["expiration"],
        "url_candidature": brute["apply"]["url"],
        # is_delegated : offre publiée par un tiers (en pratique un organisme de formation) pour une entreprise
        "exclusion": motif_exclusion(brute["workplace"]["name"], offre["title"], brute.get("is_delegated", False)),
    }


def nettoyer_offre_france_travail(brute: dict) -> dict:
    """Même forme que nettoyer_offre() (mêmes clés, dans le même ordre) pour une offre de l'API France Travail."""
    lieu = brute["lieuTravail"]
    entreprise = brute.get("entreprise") or {}
    origine = brute.get("origineOffre") or {}
    partenaires = origine.get("partenaires") or []
    formations = brute.get("formations") or []
    duree = re.search(r"(\d+)\s*mois", brute.get("typeContratLibelle") or "", re.IGNORECASE)  # « CDD - 24 Mois »
    titre = texte_propre(brute["intitule"])
    nom_entreprise = texte_propre(entreprise.get("nom"))

    return {
        "id": f"ft-{brute['id']}",
        "source": "France Travail (direct)",
        "titre": titre,
        "entreprise": nom_entreprise,
        "description_entreprise": texte_propre(entreprise.get("description")),
        "adresse": lieu.get("libelle") or "",
        "latitude": lieu["latitude"],
        "longitude": lieu["longitude"],
        "distance_km": distance_km(lieu["latitude"], lieu["longitude"]),
        "description": texte_propre(brute.get("description")),
        "codes_rome": [brute["romeCode"]] if brute.get("romeCode") else [],
        "niveau_diplome": formations[0].get("niveauLibelle", "") if formations else "",
        "types_contrat": ["Apprentissage" if "apprentissage" in brute["natureContrat"].lower() else "Professionnalisation"],
        "debut_contrat": None,
        "duree_mois": int(duree.group(1)) if duree else None,
        "teletravail": None,
        "date_publication": brute["dateCreation"],
        "date_expiration": None,
        # Offre d'un site partenaire (Meteojob, Directemploi...) : on postule sur ce site
        "url_candidature": ((brute.get("contact") or {}).get("urlPostulation")
                            or (partenaires[0]["url"] if partenaires else origine.get("urlOrigine"))),
        "exclusion": motif_exclusion(nom_entreprise, titre),
    }


def nettoyer_offre_site(offre: dict) -> dict:
    """Même forme que nettoyer_offre() (mêmes clés, dans le même ordre) pour une offre d'un site d'emploi."""
    titre, entreprise = texte_propre(offre["titre"]), texte_propre(offre["entreprise"])
    return {
        "id": offre["id"],
        "source": offre["source"],
        "titre": titre,
        "entreprise": entreprise,
        "description_entreprise": "",
        "adresse": offre["adresse"],
        "latitude": offre["latitude"],
        "longitude": offre["longitude"],
        "distance_km": distance_km(offre["latitude"], offre["longitude"]),
        "description": texte_propre(offre["description"]),
        "codes_rome": [],
        "niveau_diplome": offre["niveau_diplome"],
        "types_contrat": ["Apprentissage"],
        "debut_contrat": None,
        "duree_mois": offre["duree_mois"],
        "teletravail": offre["teletravail"],
        "date_publication": offre["date_publication"],  # None (JobTeaser) : la date de première apparition compte
        "date_expiration": None,
        "url_candidature": offre["url_candidature"],
        "exclusion": motif_exclusion(entreprise, titre),
    }


def url_sans_suivi(url: str | None) -> str:
    """Adresse sans paramètres de suivi (utm_source...), pour reconnaître la même offre relayée deux fois."""
    if not url:
        return ""
    morceaux = urlsplit(url)
    return f"{morceaux.netloc.removeprefix('www.')}{morceaux.path}".rstrip("/").lower()


def cle_titre_entreprise(offre: dict) -> str | None:
    """« titre|entreprise » sans accents, casse, ponctuation ni mention H/F ; None si l'entreprise est inconnue
    (un titre générique seul, « Technicien informatique », confondrait des offres différentes)."""
    if not offre["entreprise"]:
        return None
    texte = unicodedata.normalize("NFKD", f"{offre['titre']}|{offre['entreprise']}").encode("ascii", "ignore").decode()
    texte = re.sub(r"\b[hf]\s*/\s*[hf](\s*/\s*x)?\b", "", texte.lower())
    return re.sub(r"[^a-z0-9|]", "", texte)


def offres_france_travail(offres_lba: list[dict]) -> list[dict]:
    """Offres France Travail de la zone de recherche, hors doublons de La bonne alternance (qui en relaie une partie
    sous ses propres identifiants : on compare le lien de candidature, puis le titre et l'entreprise)."""
    urls_connues = {url_sans_suivi(o["url_candidature"]) for o in offres_lba} - {""}
    cles_connues = {cle_titre_entreprise(o) for o in offres_lba} - {None}

    offres = {}
    for brute in france_travail.rechercher(DEPARTEMENTS, CODES_ROME_FRANCE_TRAVAIL):
        offre = nettoyer_offre_france_travail(brute)
        if offre["distance_km"] > RAYON_KM:  # même zone que La bonne alternance (départements + rayon)
            continue
        if url_sans_suivi(offre["url_candidature"]) in urls_connues or cle_titre_entreprise(offre) in cles_connues:
            continue
        # Offre de La bonne alternance relayée par France Travail : si La bonne alternance ne la renvoie pas pour notre
        # recherche, on ne la réintroduit pas (constaté en septembre 2026 : uniquement des écoles et CFA)
        if url_sans_suivi(offre["url_candidature"]).startswith("labonnealternance.apprentissage.beta.gouv.fr/"):
            continue
        offres[offre["id"]] = offre
    return list(offres.values())


def offres_sites_emploi(connues: list[dict]) -> tuple[list[dict], dict[str, int], list[str]]:
    """Offres des sites d'emploi dans la zone, aux métiers de l'informatique et absentes des offres déjà connues (même
    règle de doublon que pour France Travail). Renvoie (offres, nombre retenu par site, avertissements) : un site
    qui ne répond plus comme prévu est sauté, les autres sont gardés."""
    urls_connues = {url_sans_suivi(o["url_candidature"]) for o in connues} - {""}
    cles_connues = {cle_titre_entreprise(o) for o in connues} - {None}
    zone = {"latitude": LATITUDE_CENTRE, "longitude": LONGITUDE_CENTRE, "rayon_km": RAYON_KM,
            "departements": DEPARTEMENTS}
    offres, comptes, avertissements = [], {}, []
    for site, interroger in sites_emploi.SITES.items():
        try:
            brutes = interroger(zone)
        except Exception as erreur:  # page ou service modifié, site injoignable : on continue sans lui
            avertissements.append(f"{site} indisponible : {type(erreur).__name__} {erreur}"[:200])
            continue
        comptes[site] = 0
        for offre in map(nettoyer_offre_site, brutes):
            cle = cle_titre_entreprise(offre)
            if (offre["distance_km"] > RAYON_KM or not METIER_INFORMATIQUE.search(offre["titre"])
                    or METIER_HORS_CIBLE.search(offre["titre"])
                    or url_sans_suivi(offre["url_candidature"]) in urls_connues or cle in cles_connues):
                continue
            urls_connues.add(url_sans_suivi(offre["url_candidature"]))
            cles_connues.add(cle)
            offres.append(offre)
            comptes[site] += 1
    return offres, comptes, avertissements


def ville(adresse: str | None) -> str:
    """« 6 RUE X 91260 JUVISY-SUR-ORGE » → « JUVISY-SUR-ORGE » (sans « CEDEX »), en majuscules comme l'annuaire."""
    trouve = re.search(r"\b\d{5}\s+(.+)$", adresse or "")
    return re.sub(r"\s+CEDEX\b.*$", "", trouve.group(1).strip().upper()) if trouve else ""


def nettoyer_entreprise(brute: dict) -> dict:
    """Entreprise susceptible de recruter sans offre publiée (piste de candidature spontanée)."""
    lieu = brute["workplace"]["location"]
    longitude, latitude = lieu["geopoint"]["coordinates"]
    naf = brute["workplace"]["domain"].get("naf") or {}
    adresse = lieu.get("address") or ""

    return {
        "id": brute["identifier"]["id"],
        "siret": brute["workplace"]["siret"],
        "nom": texte_propre(brute["workplace"]["name"]),
        "adresse": adresse,
        "ville": ville(adresse),
        "latitude": latitude,
        "longitude": longitude,
        "distance_km": distance_km(latitude, longitude),
        "taille": brute["workplace"]["size"],
        "categorie": None,  # complétée par l'annuaire si l'entreprise y figure
        "secteur": naf.get("label", ""),
        "telephone": brute["apply"]["phone"],
        "url_candidature": brute["apply"]["url"],
        "origine": "La bonne alternance",
        # La bonne alternance range aussi des CSE (comités d'entreprise) parmi les recruteurs du numérique
        "exclusion": motif_exclusion(brute["workplace"]["name"])
                     or ("comité social et économique ou syndicat" if "syndicat" in naf.get("label", "").lower() else None),
    }


def nettoyer_entreprise_annuaire(brute: dict) -> dict | None:
    """Même forme que nettoyer_entreprise() pour une entreprise de l'annuaire ; l'établissement retenu est le plus
    proche du centre de recherche. None si aucun établissement n'est situé (établissements non diffusibles)."""
    if not brute["etablissements"]:
        return None
    etablissement = min(brute["etablissements"], key=lambda e: distance_km(e["latitude"], e["longitude"]))

    return {
        "id": f"siren-{brute['siren']}",
        "siret": etablissement["siret"],
        "nom": texte_propre(brute["nom"]),
        "adresse": etablissement["adresse"],
        "ville": etablissement["commune"],
        "latitude": etablissement["latitude"],
        "longitude": etablissement["longitude"],
        "distance_km": distance_km(etablissement["latitude"], etablissement["longitude"]),
        "taille": annuaire.TRANCHES.get(brute["tranche"]),
        "categorie": brute["categorie"],
        "secteur": annuaire.SECTEURS.get(brute["naf"], brute["naf"] or ""),
        "telephone": None,
        "url_candidature": None,
        "origine": "Annuaire des entreprises",
        "exclusion": motif_exclusion(brute["nom"]),
    }


def entreprises_annuaire(entreprises_lba: list[dict]) -> list[dict]:
    """Entreprises de 50 salariés et plus de l'annuaire, dans la zone et absentes de La bonne alternance.

    Pour celles que La bonne alternance connaît déjà (même SIREN), on complète la catégorie et on retient l'effectif
    de l'entreprise entière : La bonne alternance donne celui de l'établissement, souvent bien plus petit.
    """
    connues: dict[str, list[dict]] = {}
    for entreprise in entreprises_lba:
        if entreprise["siret"]:
            connues.setdefault(entreprise["siret"][:9], []).append(entreprise)  # SIREN = 9 premiers chiffres

    nouvelles = []
    for brute in annuaire.entreprises(DEPARTEMENTS):
        if brute["siren"] in connues:
            for entreprise in connues[brute["siren"]]:
                entreprise["categorie"] = brute["categorie"]
                entreprise["taille"] = annuaire.TRANCHES.get(brute["tranche"], entreprise["taille"])
            continue
        entreprise = nettoyer_entreprise_annuaire(brute)
        if entreprise and entreprise["distance_km"] <= RAYON_KM:
            nouvelles.append(entreprise)
    return nouvelles


def appeler_api(codes_rome: list[str]) -> dict:
    """Appelle la recherche de l'API avec la zone de recherche et les codes ROME donnés."""
    parametres = {
        "latitude": LATITUDE_CENTRE,
        "longitude": LONGITUDE_CENTRE,
        "radius": RAYON_KM,
        "romes": ",".join(codes_rome),
        "departements": DEPARTEMENTS,  # httpx répète le paramètre : departements=75&departements=91...
    }
    entetes = {"Authorization": f"Bearer {os.environ['LBA_API_TOKEN']}"}
    reponse = httpx.get(f"{API_LBA}/job/v1/search", params=parametres, headers=entetes, timeout=60)
    reponse.raise_for_status()
    resultats = reponse.json()
    for alerte in resultats["warnings"]:
        print(f"Avertissement API : {alerte['message']}")
    return resultats


def rechercher() -> tuple[list[dict], list[dict]]:
    """Renvoie (offres, entreprises), nettoyées et sans doublons, via deux appels ciblés."""
    jobs = appeler_api(CODES_ROME_OFFRES)["jobs"]
    recruteurs = appeler_api(CODES_ROME_ENTREPRISES)["recruiters"]

    # Un dictionnaire indexé par id élimine les doublons (même offre renvoyée par plusieurs sources)
    offres = {o["id"]: o for o in map(nettoyer_offre, jobs)}
    entreprises = {e["id"]: e for e in map(nettoyer_entreprise, recruteurs)}
    return list(offres.values()), list(entreprises.values())


def collecter() -> dict:
    """Collecte les offres et entreprises, les enregistre dans SQLite et renvoie les compteurs.

    France Travail, les sites d'emploi et l'annuaire des entreprises sont des sources d'appoint : si l'un ne répond
    pas, le reste est tout de même enregistré et l'erreur est renvoyée dans « avertissement ».
    """
    offres, entreprises = rechercher()
    offres_ft, entreprises_ann, avertissements = [], [], []
    if france_travail.configure():
        try:
            offres_ft = offres_france_travail(offres)
        except httpx.HTTPError as erreur:
            avertissements.append(f"France Travail indisponible, offres de La bonne alternance seules : {erreur}")
    offres += offres_ft
    offres_sites, par_site, alertes_sites = offres_sites_emploi(offres)
    avertissements += alertes_sites
    try:
        entreprises_ann = entreprises_annuaire(entreprises)
    except httpx.HTTPError as erreur:
        avertissements.append(f"Annuaire des entreprises indisponible : {erreur}")
    offres += offres_sites
    entreprises += entreprises_ann
    date_collecte = stockage.maintenant()
    # closing() ferme la connexion ; un simple « with connexion » ne ferait que valider la transaction
    with closing(stockage.connecter()) as connexion:
        nouvelles_offres = stockage.enregistrer(connexion, "offres", offres, date_collecte)
        nouvelles_entreprises = stockage.enregistrer(connexion, "entreprises", entreprises, date_collecte)
    return {
        "date": date_collecte,
        "offres": len(offres),
        "offres_france_travail": len(offres_ft),
        "offres_sites": len(offres_sites),
        "offres_par_site": par_site,
        "nouvelles_offres": nouvelles_offres,
        "entreprises": len(entreprises),
        "entreprises_annuaire": len(entreprises_ann),
        "nouvelles_entreprises": nouvelles_entreprises,
        "avertissement": " · ".join(avertissements) or None,
    }


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    bilan = collecter()
    if bilan["avertissement"]:
        print(bilan["avertissement"])
    print(f"{bilan['offres']} offres collectées (dont {bilan['offres_france_travail']} via France Travail et "
          f"{bilan['offres_sites']} via les sites d'emploi), dont {bilan['nouvelles_offres']} nouvelles")
    for site, nombre in bilan["offres_par_site"].items():
        print(f"  {site} : {nombre}")
    print(f"{bilan['entreprises']} entreprises collectées (dont {bilan['entreprises_annuaire']} via l'annuaire), "
          f"dont {bilan['nouvelles_entreprises']} nouvelles")


if __name__ == "__main__":
    main()
