"""Entreprises ciblées par les candidatures spontanées : liste, file de préparation, emails rédigés, contacts."""

import json
import sqlite3
from datetime import UTC, datetime

from src.bd.connexion import inserer, maintenant


def chercher_entreprises(connexion: sqlite3.Connection, nom: str) -> list[sqlite3.Row]:
    return connexion.execute(
        "SELECT * FROM entreprises WHERE nom LIKE ? ORDER BY distance_km", (f"%{nom}%",)
    ).fetchall()


def lister_entreprises(connexion: sqlite3.Connection) -> list[sqlite3.Row]:
    """Entreprises de la dernière collecte (hors écoles), avec leur avancement : emails rédigés, CV adaptés,
    candidatures envoyées et état de la préparation automatique."""
    return connexion.execute(
        """
        SELECT e.*,
               (SELECT COUNT(*) FROM emails m WHERE m.entreprise_id = e.id) AS nb_emails,
               (SELECT COUNT(*) FROM cv_adaptes v WHERE v.offre_id = 'ent-' || e.id) AS nb_cv,
               (SELECT COUNT(*) FROM candidatures c WHERE c.entreprise_id = e.id) AS nb_candidatures,
               p.statut AS preparation, p.erreur AS erreur_preparation
        FROM entreprises e LEFT JOIN preparations p ON p.entreprise_id = e.id
        WHERE e.derniere_vue = (SELECT MAX(derniere_vue) FROM entreprises) AND e.exclusion IS NULL
        ORDER BY e.distance_km
        """
    ).fetchall()


def entreprise_par_id(connexion: sqlite3.Connection, entreprise_id: str) -> sqlite3.Row | None:
    return connexion.execute("SELECT * FROM entreprises WHERE id = ?", (entreprise_id,)).fetchone()


def entreprises_recherchees(connexion: sqlite3.Connection) -> list[sqlite3.Row]:
    """Entreprises sur lesquelles une recherche (email) a déjà été faite."""
    return connexion.execute(
        "SELECT DISTINCT e.id, e.nom FROM entreprises e JOIN emails m ON m.entreprise_id = e.id ORDER BY e.nom"
    ).fetchall()


# ---------------------------------------------------------------- File de préparation des candidatures spontanées

def demander_preparations(connexion: sqlite3.Connection, entreprise_ids: list[str]) -> None:
    """Met ces entreprises en file (une entreprise en cours de préparation n'est pas touchée)."""
    date = maintenant()
    with connexion:
        connexion.executemany(
            """INSERT INTO preparations (entreprise_id, statut, date_demande, date_maj) VALUES (?, 'en attente', ?, ?)
               ON CONFLICT(entreprise_id) DO UPDATE SET statut = 'en attente', erreur = NULL,
                   date_demande = excluded.date_demande, date_maj = excluded.date_maj
               WHERE preparations.statut != 'en cours'""",
            [(entreprise_id, date, date) for entreprise_id in entreprise_ids],
        )


def prochaine_preparation(connexion: sqlite3.Connection) -> str | None:
    ligne = connexion.execute(
        "SELECT entreprise_id FROM preparations WHERE statut = 'en attente' ORDER BY date_demande LIMIT 1").fetchone()
    return ligne[0] if ligne else None


def changer_preparation(connexion: sqlite3.Connection, entreprise_id: str, statut: str, erreur: str | None = None) -> None:
    with connexion:
        connexion.execute("UPDATE preparations SET statut = ?, erreur = ?, date_maj = ? WHERE entreprise_id = ?",
                          (statut, erreur, maintenant(), entreprise_id))


def statut_preparation(connexion: sqlite3.Connection, entreprise_id: str) -> str | None:
    ligne = connexion.execute("SELECT statut FROM preparations WHERE entreprise_id = ?", (entreprise_id,)).fetchone()
    return ligne[0] if ligne else None


def reprendre_preparations_interrompues(connexion: sqlite3.Connection) -> None:
    """Préparations restées « en cours » après un arrêt brutal : remises en file."""
    with connexion:
        connexion.execute("UPDATE preparations SET statut = 'en attente' WHERE statut = 'en cours'")


def ecarter_entreprises(connexion: sqlite3.Connection, entreprise_ids: list[str]) -> None:
    """« Pas pour moi » : l'entreprise sort de la file « À envoyer » et n'est plus choisie automatiquement.
    Une entreprise en cours de préparation n'est pas touchée."""
    date = maintenant()
    with connexion:
        connexion.executemany(
            """INSERT INTO preparations (entreprise_id, statut, date_demande, date_maj) VALUES (?, 'écartée', ?, ?)
               ON CONFLICT(entreprise_id) DO UPDATE SET statut = 'écartée', erreur = NULL, date_maj = excluded.date_maj
               WHERE preparations.statut != 'en cours'""",
            [(entreprise_id, date, date) for entreprise_id in entreprise_ids],
        )


def retablir_entreprise(connexion: sqlite3.Connection, entreprise_id: str) -> None:
    """Annule « écartée » : l'entreprise redevient « à contacter », ou « prête » si un email est déjà rédigé."""
    with connexion:
        connexion.execute("DELETE FROM preparations WHERE entreprise_id = ? AND statut = 'écartée'", (entreprise_id,))


def preparations_du_jour(connexion: sqlite3.Connection) -> int:
    """Préparations demandées depuis minuit (heure locale) : plafond quotidien de consommation du quota Claude."""
    minuit = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    return connexion.execute(
        "SELECT COUNT(*) FROM preparations WHERE statut != 'écartée' AND date_demande >= ?",
        (minuit.astimezone(UTC).isoformat(timespec="seconds"),),
    ).fetchone()[0]


def etat_preparations(connexion: sqlite3.Connection) -> dict:
    """{statut: nombre}, le nom de l'entreprise en cours et la raison d'un report (limite Claude atteinte...)."""
    etat = dict(connexion.execute("SELECT statut, COUNT(*) FROM preparations GROUP BY statut").fetchall())
    en_cours = connexion.execute(
        """SELECT e.nom FROM preparations p JOIN entreprises e ON e.id = p.entreprise_id
           WHERE p.statut = 'en cours' LIMIT 1""").fetchone()
    reportee = connexion.execute(
        "SELECT erreur FROM preparations WHERE statut = 'en attente' AND erreur IS NOT NULL LIMIT 1").fetchone()
    return {**etat, "nom_en_cours": en_cours[0] if en_cours else None, "raison_attente": reportee[0] if reportee else None}


# ---------------------------------------------------------------- Emails de candidature rédigés par Claude

def enregistrer_email(connexion: sqlite3.Connection, email: dict) -> int:
    return inserer(connexion, "emails", email)


def emails_entreprise(connexion: sqlite3.Connection, entreprise_id: str) -> list[sqlite3.Row]:
    return connexion.execute(
        "SELECT * FROM emails WHERE entreprise_id = ? ORDER BY date DESC", (entreprise_id,)
    ).fetchall()


def email_par_id(connexion: sqlite3.Connection, email_id: int | None) -> sqlite3.Row | None:
    if email_id is None:
        return None
    return connexion.execute("SELECT * FROM emails WHERE id = ?", (email_id,)).fetchone()


# ---------------------------------------------------------------- Contacts : recherches Hunter.io et contact recommandé

def hunter_en_cache(connexion: sqlite3.Connection, cle: str) -> dict | None:
    ligne = connexion.execute("SELECT resultat FROM recherches_hunter WHERE cle = ?", (cle,)).fetchone()
    return json.loads(ligne["resultat"]) if ligne else None


def enregistrer_hunter(connexion: sqlite3.Connection, cle: str, resultat: dict) -> None:
    with connexion:
        connexion.execute("INSERT OR REPLACE INTO recherches_hunter (cle, resultat, date) VALUES (?, ?, ?)",
                          (cle, json.dumps(resultat, ensure_ascii=False), maintenant()))


def hunter_par_entreprise(connexion: sqlite3.Connection, entreprise_id: str) -> list[sqlite3.Row]:
    return connexion.execute("SELECT * FROM recherches_hunter WHERE cle LIKE ?", (f"{entreprise_id}|%",)).fetchall()


def recommandation_contact(connexion: sqlite3.Connection, entreprise_id: str) -> sqlite3.Row | None:
    return connexion.execute("SELECT * FROM recommandations_contact WHERE entreprise_id = ?", (entreprise_id,)).fetchone()


def enregistrer_recommandation(connexion: sqlite3.Connection, entreprise_id: str, email: str, raison: str) -> None:
    with connexion:
        connexion.execute(
            "INSERT OR REPLACE INTO recommandations_contact (entreprise_id, email, raison, date) VALUES (?, ?, ?, ?)",
            (entreprise_id, email, raison, maintenant()))
