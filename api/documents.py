"""Les documents que Claude a rédigés pour une cible : la lettre de motivation et le CV adapté.

Une cible est une offre (son identifiant) ou une entreprise, pour une candidature spontanée (PREFIXE_ENTREPRISE suivi
de son identifiant) : la base range les deux dans les mêmes tables. Partagé par la fiche d'une entreprise et par le
détail d'une offre.
"""

import json
import sqlite3
from pathlib import Path

from src import bd
from src.candidat.profil import CHEMIN_CV
from src.documents.cv_adapte import DOSSIER_CV
from src.documents.lettre import DOSSIER_LETTRES


def retrouver(chemin_enregistre: str, dossier: Path) -> Path | None:
    """Le PDF dont la base garde le chemin. Ce chemin est absolu : si le projet a été déplacé depuis, le fichier
    est retrouvé par son nom dans le dossier où il a été rangé."""
    for chemin in (Path(chemin_enregistre), dossier / Path(chemin_enregistre).name):
        if chemin.exists():
            return chemin
    return None


def cv_a_joindre(c: sqlite3.Connection, cible: str) -> tuple[Path, bool] | None:
    """(fichier, adapté ?) : le dernier CV adapté à la cible, sinon le CV du profil, sinon rien."""
    versions = bd.cv_adaptes(c, cible)
    adapte = retrouver(versions[0]["chemin_pdf"], DOSSIER_CV) if versions else None
    if adapte:
        return adapte, True
    return (CHEMIN_CV, False) if CHEMIN_CV.exists() else None


def lettre_a_joindre(c: sqlite3.Connection, cible: str) -> Path | None:
    """La dernière lettre de motivation rédigée pour la cible, s'il y en a une."""
    versions = bd.lettres_adaptees(c, cible)
    return retrouver(versions[0]["chemin_pdf"], DOSSIER_LETTRES) if versions else None


def lettre_redigee(c: sqlite3.Connection, cible: str) -> dict | None:
    """La dernière lettre rédigée pour la cible, à relire avant de l'envoyer."""
    versions = bd.lettres_adaptees(c, cible)
    if not versions:
        return None
    derniere = versions[0]
    return {
        "objet": derniere["objet"],
        "paragraphes": json.loads(derniere["paragraphes"]),
        "date": derniere["date"],
        "versions": len(versions),
        "pdf": retrouver(derniere["chemin_pdf"], DOSSIER_LETTRES) is not None,
    }


def cv_redige(c: sqlite3.Connection, cible: str) -> dict | None:
    """Le dernier CV adapté à la cible : ce qui a changé, les alertes et le conseil de Claude."""
    versions = bd.cv_adaptes(c, cible)
    if not versions:
        return None
    dernier = versions[0]
    return {
        "changements": json.loads(dernier["changements"]),
        "alertes": json.loads(dernier["alertes"]),
        "conseil": dernier["conseil"],
        "date": dernier["date"],
        "versions": len(versions),
        "pdf": retrouver(dernier["chemin_pdf"], DOSSIER_CV) is not None,
    }
