"""CV adaptés, lettres de motivation, et compétences confirmées par l'utilisateur pour les rédiger."""

import json
import sqlite3

from src.bd.connexion import maintenant


def competences_declarees(connexion: sqlite3.Connection) -> list[sqlite3.Row]:
    return connexion.execute("SELECT * FROM competences_declarees ORDER BY nom").fetchall()


def declarer_competence(connexion: sqlite3.Connection, competence: dict) -> None:
    colonnes = list(competence) + ["date"]
    with connexion:
        connexion.execute(
            f"INSERT OR REPLACE INTO competences_declarees ({', '.join(colonnes)}) VALUES ({', '.join('?' for _ in colonnes)})",
            [*competence.values(), maintenant()],
        )


def analyse_offre(connexion: sqlite3.Connection, offre_id: str, profil_hash: str) -> list[dict] | None:
    ligne = connexion.execute(
        "SELECT competences FROM analyses_offres WHERE offre_id = ? AND profil_hash = ?", (offre_id, profil_hash)
    ).fetchone()
    return json.loads(ligne["competences"]) if ligne else None


def enregistrer_analyse(connexion: sqlite3.Connection, offre_id: str, profil_hash: str, competences: list[dict]) -> None:
    with connexion:
        connexion.execute(
            "INSERT OR REPLACE INTO analyses_offres (offre_id, profil_hash, competences, date) VALUES (?, ?, ?, ?)",
            (offre_id, profil_hash, json.dumps(competences, ensure_ascii=False), maintenant()),
        )


def cv_adaptes(connexion: sqlite3.Connection, offre_id: str) -> list[sqlite3.Row]:
    return connexion.execute("SELECT * FROM cv_adaptes WHERE offre_id = ? ORDER BY id DESC", (offre_id,)).fetchall()


def tous_cv_adaptes(connexion: sqlite3.Connection, limite: int = 12) -> list[sqlite3.Row]:
    """Derniers CV générés, toutes cibles confondues, avec le nom de la cible."""
    return connexion.execute(
        """
        SELECT v.*, COALESCE(e.nom, x.titre, o.titre, v.offre_id) AS cible
        FROM cv_adaptes v
        LEFT JOIN entreprises e ON 'ent-' || e.id = v.offre_id
        LEFT JOIN offres_externes x ON x.id = v.offre_id
        LEFT JOIN offres o ON o.id = v.offre_id
        ORDER BY v.id DESC LIMIT ?
        """,
        (limite,),
    ).fetchall()


def lettres_adaptees(connexion: sqlite3.Connection, offre_id: str) -> list[sqlite3.Row]:
    return connexion.execute("SELECT * FROM lettres_adaptees WHERE offre_id = ? ORDER BY id DESC", (offre_id,)).fetchall()
