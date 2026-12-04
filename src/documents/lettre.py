"""Lettre de motivation adaptée à une offre ou à une candidature spontanée : certains formulaires de candidature
en demandent une en plus du CV.

Claude ne rédige que le texte (objet + paragraphes) ; les coordonnées du candidat viennent de la signature locale
et l'adresse de l'entreprise de la base, jamais envoyées à Claude (même minimisation que pour le CV et les emails).
Mise en page HTML simple, rendue en PDF avec le même moteur (Edge) que le CV.
"""

import html as html_module
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field
from pypdf import PdfReader

from src import bd
from src.candidat.profil import charger_profil, profil_complet
from src.candidatures.candidature import lire_signature
from src.candidatures.cibles import PREFIXE_ENTREPRISE, PREFIXE_EXTERNE, contexte_cible
from src.config import DOSSIER_DATA
from src.documents import cv_modele
from src.documents.cv_adapte import identite
from src.documents.cv_adapte import nom_fichier as nom_fichier_cv
from src.ia.llm_client import generer_json

DOSSIER_LETTRES = DOSSIER_DATA / "lettres"
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
TENTATIVES_RACCOURCISSEMENT = 1  # au-delà, on laisse une lettre de 2 pages plutôt que la vider de son contenu


class LettreMotivation(BaseModel):
    objet: str = Field(description="Ex. « Candidature à un poste d'alternant développeur full stack »")
    paragraphes: list[str] = Field(
        description="3 à 5 paragraphes du corps de la lettre, sans formule d'appel ni formule de politesse finale "
                    "(ajoutées automatiquement)")


@dataclass
class Resultat:
    chemin_pdf: str
    objet: str
    alerte: str | None = None


SYSTEME = """Tu rédiges une lettre de motivation pour une alternance, en français, en vouvoyant.
Elle doit tenir sur UNE SEULE PAGE A4 imprimée : c'est une contrainte stricte, pas une préférence.

Structure en 3 à 5 paragraphes (sans « Madame, Monsieur » ni formule de politesse finale : ajoutées automatiquement) :
1. Accroche : le poste ou l'entreprise visée, et pourquoi ce candidat s'y intéresse précisément
   (pas de formule générique comme « passionné d'informatique depuis toujours »).
2. Une ou deux preuves concrètes tirées du profil (expérience, projet, résultat chiffré) reliées aux besoins
   de l'offre ou à l'activité réelle de l'entreprise.
3. Ce que le candidat apporte, son rythme d'alternance et sa disponibilité.
4. Une conclusion qui donne envie d'un entretien, sans mendier.

Règles :
- N'invente jamais une compétence, un outil, une expérience ou un résultat absent du profil.
- Reprends le rôle du candidat tel qu'il est écrit dans le profil, sans l'embellir
  (« tests et débogage de scripts » ne devient pas « j'ai développé des scripts »).
- Candidature spontanée (fiche d'entreprise, sans offre) : appuie-toi sur son activité réelle ; n'invente
  ni intitulé de poste ni mission.
- 280 à 340 mots au total (une lettre plus longue ne tient pas sur une page), en phrases pleines (pas de tirets ni de puces).
- Français soigné, sans formule creuse (« je me permets de vous adresser », « votre dynamique entreprise »)."""

SYSTEME_RACCOURCIR = """Cette lettre de motivation déborde d'une page A4. Raccourcis chaque paragraphe d'environ 20 %,
en gardant le sens, les faits et les chiffres. Renvoie le même nombre de paragraphes, dans le même ordre."""


def generer_contenu(cible_id: str) -> LettreMotivation:
    profil, _ = charger_profil()
    prompt = f"## Cible\n{contexte_cible(cible_id)}\n\n## Profil du candidat\n{profil_complet(profil)}"
    return generer_json(prompt, SYSTEME, LettreMotivation)


def raccourcir(contenu: LettreMotivation) -> LettreMotivation:
    prompt = f"Objet : {contenu.objet}\n\n" + "\n\n".join(contenu.paragraphes)
    return generer_json(prompt, SYSTEME_RACCOURCIR, LettreMotivation, effort="low")


def destinataire(cible_id: str) -> dict:
    """Nom et adresse de l'entreprise visée, pour l'en-tête (valeurs à None si inconnues)."""
    with closing(bd.connecter()) as c:
        if cible_id.startswith(PREFIXE_ENTREPRISE):
            entreprise = bd.entreprise_par_id(c, cible_id.removeprefix(PREFIXE_ENTREPRISE))
            return {"nom": entreprise["nom"], "adresse": entreprise["adresse"]} if entreprise else {"nom": None, "adresse": None}
        if cible_id.startswith(PREFIXE_EXTERNE):
            offre = bd.offre_externe(c, cible_id)
            return {"nom": offre["entreprise"] if offre else None, "adresse": None}
        offre = bd.offre_par_id(c, cible_id)
        return {"nom": offre["entreprise"], "adresse": offre["adresse"]} if offre else {"nom": None, "adresse": None}


MODELE_HTML = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<style>
  @page {{ size: A4; margin: 2.2cm 2.6cm 1.8cm 2.6cm; }}
  body {{ font-family: "Segoe UI", Arial, sans-serif; font-size: 11pt; line-height: 1.45; color: #1a1a1a; margin: 0; }}
  .expediteur {{ line-height: 1.35; }}
  .destinataire {{ margin-top: 2.2em; text-align: right; line-height: 1.35; }}
  .date {{ margin-top: 1.8em; text-align: right; }}
  .objet {{ margin-top: 2.2em; font-weight: 600; }}
  .corps {{ margin-top: 1.3em; }}
  .corps p {{ margin: 0 0 0.9em; text-align: justify; }}
  .signature {{ margin-top: 0.8em; }}
</style>
</head>
<body>
  <div class="expediteur">{expediteur}</div>
  <div class="destinataire">{destinataire}</div>
  <div class="date">Le {date}</div>
  <div class="objet">Objet : {objet}</div>
  <div class="corps">
    <p>Madame, Monsieur,</p>
    {paragraphes}
    <p>Je vous prie d'agréer, Madame, Monsieur, l'expression de mes salutations distinguées.</p>
  </div>
  <div class="signature">{prenom}</div>
</body>
</html>"""


def _document(contenu: LettreMotivation, cible_id: str) -> str:
    expediteur = "<br>".join(html_module.escape(ligne) for ligne in lire_signature().splitlines())
    prenom, nom = identite()
    cible = destinataire(cible_id)
    lignes_destinataire = [ligne for ligne in (cible["nom"], cible["adresse"]) if ligne]
    aujourdhui = date.today()
    return MODELE_HTML.format(
        expediteur=expediteur,
        destinataire="<br>".join(html_module.escape(ligne) for ligne in lignes_destinataire),
        date=f"{aujourdhui.day} {MOIS[aujourdhui.month - 1]} {aujourdhui.year}",
        objet=html_module.escape(contenu.objet),
        paragraphes="\n    ".join(f"<p>{html_module.escape(p)}</p>" for p in contenu.paragraphes),
        prenom=html_module.escape(f"{prenom} {nom}".strip()),
    )


def nom_fichier(cible_id: str, cible: str | None = None) -> str:
    """« Crombez_Zayd_LM_Tibco.pdf », même résolution du nom de la cible que pour le CV."""
    return nom_fichier_cv(cible_id, cible).replace("_CV_", "_LM_")


def _imprimer(contenu: LettreMotivation, cible_id: str, chemin_pdf: Path) -> None:
    prenom, nom = identite()
    html = _document(contenu, cible_id)
    cv_modele.imprimer_pdf(html, chemin_pdf, f"{nom} {prenom} Lettre de motivation".strip(), f"{prenom} {nom}".strip())


def adapter(cible_id: str, progression: callable = lambda message: None) -> Resultat:
    """Génère la lettre (Claude), la met en page et produit le PDF (une page : raccourcie une fois si besoin)."""
    contenu = generer_contenu(cible_id)
    DOSSIER_LETTRES.mkdir(parents=True, exist_ok=True)
    chemin_pdf = DOSSIER_LETTRES / f"{date.today():%Y-%m-%d}_{cible_id}.pdf"
    _imprimer(contenu, cible_id, chemin_pdf)

    alerte = None
    for _ in range(TENTATIVES_RACCOURCISSEMENT):
        if len(PdfReader(chemin_pdf).pages) <= 1:
            break
        progression("La lettre déborde d'une page : raccourcissement…")
        contenu = raccourcir(contenu)
        _imprimer(contenu, cible_id, chemin_pdf)
    else:
        if len(PdfReader(chemin_pdf).pages) > 1:
            alerte = "La lettre fait plus d'une page malgré le raccourcissement : vérifie l'aperçu."

    with closing(bd.connecter()) as c:
        bd.inserer(c, "lettres_adaptees", {
            "offre_id": cible_id, "chemin_pdf": str(chemin_pdf), "objet": contenu.objet,
            "paragraphes": contenu.paragraphes, "date": bd.maintenant()})
    return Resultat(str(chemin_pdf), contenu.objet, alerte)
