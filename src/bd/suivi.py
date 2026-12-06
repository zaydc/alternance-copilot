"""Suivi des candidatures envoyées et de leurs relances."""

import sqlite3

from src.bd.connexion import inserer, maintenant

# Relances : première à J+7 après l'envoi, seconde à J+7 après la première, puis on arrête
DELAI_RELANCE_JOURS = 7
MAX_RELANCES = 2
STATUTS_EN_COURS = ("envoyée", "relancée")


def enregistrer_candidature(connexion: sqlite3.Connection, candidature: dict) -> int:
    date = maintenant()
    return inserer(connexion, "candidatures", {**candidature, "date_envoi": date, "derniere_action": date})


def candidatures(connexion: sqlite3.Connection, entreprise_id: str | None = None, offre_id: str | None = None) -> list[sqlite3.Row]:
    """Toutes les candidatures (les plus récentes d'abord), éventuellement pour une entreprise ou une offre."""
    return connexion.execute(
        """
        SELECT * FROM candidatures
        WHERE (? IS NULL OR entreprise_id = ?) AND (? IS NULL OR offre_id = ?)
        ORDER BY date_envoi DESC
        """,
        (entreprise_id, entreprise_id, offre_id, offre_id),
    ).fetchall()


def candidatures_a_relancer(connexion: sqlite3.Connection) -> list[sqlite3.Row]:
    """Candidatures sans réponse dont la dernière action date d'au moins DELAI_RELANCE_JOURS jours."""
    return connexion.execute(
        f"""
        SELECT c.*, CAST(julianday('now') - julianday(c.derniere_action) AS INTEGER) AS jours_sans_reponse
        FROM candidatures c
        WHERE c.statut IN ({', '.join('?' for _ in STATUTS_EN_COURS)})
          AND c.nb_relances < ?
          AND julianday('now') - julianday(c.derniere_action) >= ?
        ORDER BY c.derniere_action
        """,
        (*STATUTS_EN_COURS, MAX_RELANCES, DELAI_RELANCE_JOURS),
    ).fetchall()

def candidature_par_id(connexion: sqlite3.Connection, candidature_id: int) -> sqlite3.Row | None:
    return connexion.execute("SELECT * FROM candidatures WHERE id = ?", (candidature_id,)).fetchone()

def changer_statut(connexion: sqlite3.Connection, candidature_id: int, statut: str) -> None:
    with connexion:
        connexion.execute("UPDATE candidatures SET statut = ? WHERE id = ?", (statut, candidature_id))


def relance_en_attente(connexion: sqlite3.Connection, candidature_id: int) -> sqlite3.Row | None:
    """Dernière relance rédigée mais pas encore envoyée pour cette candidature."""
    return connexion.execute(
        "SELECT * FROM relances WHERE candidature_id = ? AND date_envoi IS NULL ORDER BY id DESC LIMIT 1",
        (candidature_id,),
    ).fetchone()


def marquer_relance_envoyee(connexion: sqlite3.Connection, relance_id: int, candidature_id: int) -> None:
    date = maintenant()
    with connexion:  # les deux mises à jour ensemble, ou aucune
        connexion.execute("UPDATE relances SET date_envoi = ? WHERE id = ?", (date, relance_id))
        connexion.execute(
            "UPDATE candidatures SET nb_relances = nb_relances + 1, statut = 'relancée', derniere_action = ? WHERE id = ?",
            (date, candidature_id),
        )
