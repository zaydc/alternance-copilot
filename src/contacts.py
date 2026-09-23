"""Trouver qui contacter dans une entreprise, uniquement à partir de sources légitimes.

- Dirigeants : API officielle « Recherche d'entreprises » (data.gouv.fr, gratuite, sans clé).
- Adresses email : seulement celles PUBLIÉES par l'entreprise (trouvées par Claude, puis vérifiées ici).
- LinkedIn : liens de recherche préremplis que l'utilisateur ouvre lui-même. Pas de scraping : c'est interdit
  par les conditions de LinkedIn et sanctionné par la CNIL (KASPR, 240 000 €, décembre 2024).
"""

import re
from urllib.parse import quote

import httpx

API_ENTREPRISES = "https://recherche-entreprises.api.gouv.fr/search"


def dirigeants(siret: str | None) -> list[dict]:
    """Dirigeants déclarés au registre national des entreprises (nom, prénoms, qualité)."""
    if not siret:
        return []
    reponse = httpx.get(API_ENTREPRISES, params={"q": siret[:9]}, timeout=15)  # SIREN = 9 premiers chiffres du SIRET
    reponse.raise_for_status()
    resultats = reponse.json()["results"]
    if not resultats:
        return []
    return [
        # Minimisation : ni date de naissance ni nationalité, inutiles pour prendre contact
        {
            "nom": (d.get("nom") or d.get("denomination") or "").title(),
            "prenoms": (d.get("prenoms") or "").title(),
            "qualite": d.get("qualite") or "",
        }
        for d in resultats[0].get("dirigeants", [])
    ]


def liens_linkedin(nom_entreprise: str, personnes: list[dict]) -> list[tuple[str, str]]:
    """Recherches LinkedIn à ouvrir manuellement : (libellé, URL)."""
    def recherche(mots_cles: str) -> str:
        return f"https://www.linkedin.com/search/results/people/?keywords={quote(mots_cles)}"

    liens = [
        ("Recrutement / RH", recherche(f"{nom_entreprise} recrutement RH talent")),
        ("Tech (CTO, lead dev)", recherche(f"{nom_entreprise} CTO lead developer")),
        ("Tous les salariés", recherche(nom_entreprise)),
    ]
    for personne in personnes[:2]:
        nom_complet = f"{personne['prenoms'].split(' ')[0]} {personne['nom']}".strip()
        liens.append((f"{nom_complet} ({personne['qualite'] or 'dirigeant'})", recherche(f"{nom_complet} {nom_entreprise}")))
    return liens


# Classement des adresses candidates, sans appel à Claude : mots repérés dans l'usage, le poste ou l'adresse
RECRUTEMENT = re.compile(r"recrut|\brh\b|\bhr\b|job|career|carri[eè]re|talent|emploi|candidat|alternan|stage", re.I)
TECHNIQUE = re.compile(r"\bcto\b|techni|\btech\b|engineer|ing[ée]nier|d[ée]velopp|develop|\blead\b|\bdsi\b|"
                       r"informatique|syst[eè]mes? d'information", re.I)
# Exemples d'adresses que les annuaires relèvent parfois sur une page (« Jane Doe ») : jamais à utiliser
FACTICE = re.compile(r"(jane|john)[._-]?doe|^j[._-]?doe$|pr[ée]nom[._-]?nom|firstname|example|exemple", re.I)
RANG_SUR = 3  # au-delà, l'adresse est proposée mais pas choisie d'office (non vérifiée, page inaccessible…)


def adresses_classees(publiees: list[dict], trouvees: list[dict], recommandee: str | None = None) -> list[dict]:
    """Adresses utilisables pour cette entreprise, la meilleure d'abord : [{adresse, annuaire, sure, detail, source}].

    Ordre : contact recommandé par Claude, adresse de recrutement publiée, contact technique ou RH trouvé par un
    annuaire (Hunter, Prospeo), autre adresse publiée, puis le reste. Écartées : adresse absente de sa page
    source, adresse invalide, exemple factice. `annuaire` : l'adresse ne vient pas de l'entreprise (mention RGPD
    à ajouter). `sure` : assez fiable pour être choisie d'office.
    """
    candidates = []
    for publiee in publiees:
        if publiee["verifiee"] is False or FACTICE.search(publiee["adresse"].split("@")[0]):
            continue
        verifiee = "vérifiée sur la page" if publiee["verifiee"] else "page inaccessible, à vérifier"
        # « contact général (aucune adresse recrutement publiée) » : l'usage ne compte que s'il n'est pas négatif
        usage = publiee["usage"] if "aucun" not in publiee["usage"].lower() else ""
        if publiee["verifiee"] is None:
            rang = 5
        elif RECRUTEMENT.search(f"{usage} {publiee['adresse'].split('@')[0]}"):
            rang = 1
        else:
            rang = 3
        candidates.append((rang, 0, {"adresse": publiee["adresse"], "annuaire": False,
                                     "detail": f"Publiée par l'entreprise ({publiee['usage']}) · {verifiee}",
                                     "source": publiee["source"]}))
    for trouvee in trouvees:
        if trouvee["statut"] == "invalid" or FACTICE.search(trouvee["email"].split("@")[0]) or FACTICE.search(trouvee["poste"]):
            continue
        if recommandee and trouvee["email"].lower() == recommandee.lower():
            rang = 0
        elif trouvee["statut"] == "webmail":
            rang = 6
        elif trouvee["statut"] == "valid":
            rang = 2 if TECHNIQUE.search(trouvee["poste"]) or RECRUTEMENT.search(trouvee["poste"]) else 3
        else:
            rang = 4
        fiabilite = {"valid": "valide", "accept_all": "serveur qui accepte tout", "webmail": "adresse personnelle"}
        candidates.append((rang, -trouvee["score"], {
            "adresse": trouvee["email"], "annuaire": True, "source": None,
            "detail": f"{trouvee['poste'] or 'Poste inconnu'} · trouvée par annuaire, confiance {trouvee['score']}/100"
                      f" · {fiabilite.get(trouvee['statut'], 'non vérifiée')}"
                      + (" · recommandée par Claude" if rang == 0 else "")}))
    candidates.sort(key=lambda c: c[:2])
    vues, classees = set(), []
    for rang, _, candidate in candidates:
        if candidate["adresse"].lower() not in vues:
            vues.add(candidate["adresse"].lower())
            classees.append({**candidate, "sure": rang <= RANG_SUR})
    return classees


def adresse_dans_texte(adresse: str, texte: str) -> bool:
    """Cherche l'adresse, y compris masquée contre les robots : « contact [at] domaine.fr », « contact(arobase)domaine.fr »."""
    utilisateur, _, domaine = adresse.lower().strip().partition("@")
    arobase = r"(?:@|\s*[\[(]\s*(?:at|arobase|@)\s*[\])]\s*|\s+(?:at|arobase)\s+)"
    # Limites : pas de caractère d'adresse juste avant, ni de suite du domaine juste après (évite « x@site.fr.autre.com »)
    motif = rf"(?<![\w.+-]){re.escape(utilisateur)}{arobase}{re.escape(domaine)}(?![\w-]|\.\w)"
    return re.search(motif, texte.lower()) is not None


def verifier_email_publie(adresse: str, url_source: str) -> bool | None:
    """True si l'adresse figure bien sur la page source, False sinon, None si la page est inaccessible.

    Garde-fou contre une adresse inventée par le LLM.
    """
    try:
        page = httpx.get(url_source, timeout=15, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
        page.raise_for_status()
    except httpx.HTTPError:
        return None
    return adresse_dans_texte(adresse, page.text)
