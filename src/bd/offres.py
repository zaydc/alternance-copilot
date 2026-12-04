"""Offres : collectées (API et sites d'emploi), collées par l'utilisateur, et leurs notations par Claude."""

import json
import sqlite3

from src.bd.connexion import COLONNES_JSON, maintenant

# Ancienneté maximale d'une offre (date de publication) : au-delà, elle n'est ni notée ni affichée
AGE_MAX_JOURS = 14


def filtre_age(age_max_jours: int) -> tuple[str, str]:
    """Condition SQL « publiée depuis au plus N jours » (julianday comprend le format ISO de l'API) et son paramètre.
    Sans date de publication (JobTeaser n'en affiche pas), la date de première apparition en tient lieu."""
    return ("julianday(COALESCE(o.date_publication, o.premiere_vue)) >= julianday('now', ?)",
            f"-{min(age_max_jours, AGE_MAX_JOURS)} days")


def derniere_collecte(connexion: sqlite3.Connection) -> str | None:
    return connexion.execute("SELECT MAX(derniere_vue) FROM offres").fetchone()[0]


def nombre_offres_actives(connexion: sqlite3.Connection, age_max_jours: int = AGE_MAX_JOURS) -> int:
    condition_age, age = filtre_age(age_max_jours)
    return connexion.execute(
        f"""SELECT COUNT(*) FROM offres o
            WHERE o.derniere_vue = (SELECT MAX(derniere_vue) FROM offres) AND o.exclusion IS NULL AND {condition_age}""",
        (age,),
    ).fetchone()[0]


def offres_exclues(connexion: sqlite3.Connection, age_max_jours: int = AGE_MAX_JOURS) -> list[sqlite3.Row]:
    """Offres récentes masquées (organismes de formation), pour pouvoir vérifier le filtre."""
    condition_age, age = filtre_age(age_max_jours)
    return connexion.execute(
        f"""SELECT o.titre, o.entreprise, o.exclusion, o.url_candidature FROM offres o
            WHERE o.derniere_vue = (SELECT MAX(derniere_vue) FROM offres) AND o.exclusion IS NOT NULL AND {condition_age}
            ORDER BY o.entreprise""",
        (age,),
    ).fetchall()


def offre_par_id(connexion: sqlite3.Connection, offre_id: str) -> sqlite3.Row | None:
    return connexion.execute("SELECT * FROM offres WHERE id = ?", (offre_id,)).fetchone()


def offres_actives(connexion: sqlite3.Connection) -> list[sqlite3.Row]:
    """Offres de la dernière collecte (hors écoles), les mieux notées d'abord, quelle que soit leur ancienneté."""
    return connexion.execute(
        """
        SELECT o.id, o.titre, o.entreprise, MAX(n.score) AS score
        FROM offres o LEFT JOIN notations n ON n.offre_id = o.id
        WHERE o.derniere_vue = (SELECT MAX(derniere_vue) FROM offres) AND o.exclusion IS NULL
        GROUP BY o.id ORDER BY score DESC
        """
    ).fetchall()


def offres_a_noter(connexion: sqlite3.Connection, profil_hash: str) -> list[sqlite3.Row]:
    """Offres récentes de la dernière collecte, pas encore notées pour ce profil (cache)."""
    condition_age, age = filtre_age(AGE_MAX_JOURS)
    return connexion.execute(
        f"""
        SELECT o.* FROM offres o
        LEFT JOIN notations n ON n.offre_id = o.id AND n.profil_hash = ?
        WHERE n.offre_id IS NULL
          AND o.derniere_vue = (SELECT MAX(derniere_vue) FROM offres)
          AND o.exclusion IS NULL
          AND {condition_age}
        ORDER BY o.distance_km
        """,
        (profil_hash, age),
    ).fetchall()


def enregistrer_notations(connexion: sqlite3.Connection, notations: list[dict]) -> None:
    if not notations:
        return
    colonnes = list(notations[0])
    requete = f"INSERT OR REPLACE INTO notations ({', '.join(colonnes)}) VALUES ({', '.join('?' for _ in colonnes)})"
    lignes = [
        [json.dumps(v, ensure_ascii=False) if c in COLONNES_JSON else v for c, v in notation.items()]
        for notation in notations
    ]
    with connexion:
        connexion.executemany(requete, lignes)


def classement(connexion: sqlite3.Connection, profil_hash: str, age_max_jours: int = AGE_MAX_JOURS) -> list[sqlite3.Row]:
    """Offres actives et récentes notées pour ce profil, de la meilleure à la moins bonne."""
    condition_age, age = filtre_age(age_max_jours)
    return connexion.execute(
        f"""
        SELECT o.titre, o.entreprise, o.adresse, o.distance_km, o.url_candidature, o.source,
               COALESCE(o.date_publication, o.premiere_vue) AS date_publication, n.*
        FROM notations n JOIN offres o ON o.id = n.offre_id
        WHERE n.profil_hash = ? AND o.derniere_vue = (SELECT MAX(derniere_vue) FROM offres)
          AND o.exclusion IS NULL
          AND {condition_age}
        ORDER BY n.score DESC
        """,
        (profil_hash, age),
    ).fetchall()


def derniere_notation(connexion: sqlite3.Connection) -> str | None:
    return connexion.execute("SELECT MAX(date) FROM notations").fetchone()[0]


def nouvelles_offres_visibles(connexion: sqlite3.Connection, date_collecte: str) -> int:
    """Offres apparues lors de cette collecte, hors écoles et CFA."""
    return connexion.execute(
        "SELECT COUNT(*) FROM offres WHERE premiere_vue = ? AND exclusion IS NULL", (date_collecte,)
    ).fetchone()[0]


def enregistrer_offre_externe(connexion: sqlite3.Connection, offre: dict) -> None:
    colonnes = list(offre) + ["date"]
    with connexion:
        connexion.execute(
            f"INSERT OR REPLACE INTO offres_externes ({', '.join(colonnes)}) VALUES ({', '.join('?' for _ in colonnes)})",
            [*offre.values(), maintenant()])


def offres_externes(connexion: sqlite3.Connection) -> list[sqlite3.Row]:
    return connexion.execute("SELECT * FROM offres_externes ORDER BY date DESC").fetchall()


def offre_externe(connexion: sqlite3.Connection, offre_id: str) -> sqlite3.Row | None:
    return connexion.execute("SELECT * FROM offres_externes WHERE id = ?", (offre_id,)).fetchone()
