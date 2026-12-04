"""Connexion à la base SQLite, schéma, migrations et écritures génériques utilisées par les autres modules."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from src.config import CHEMIN_BASE

SCHEMA = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")

COLONNES_JSON = {"codes_rome", "types_contrat", "points_forts", "points_vigilance", "sources", "emails_publics",
                 "competences", "changements", "alertes", "offres_alternance", "paragraphes"}


def maintenant() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def connecter(chemin: Path = CHEMIN_BASE) -> sqlite3.Connection:
    """Ouvre la base (la crée si besoin) et s'assure que les tables existent."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    connexion = sqlite3.connect(chemin)
    connexion.row_factory = sqlite3.Row  # accès aux colonnes par nom : ligne["titre"]
    connexion.execute("PRAGMA foreign_keys = ON")
    connexion.executescript(SCHEMA)
    migrer(connexion)
    return connexion


# Colonnes ajoutées après la création de la base : (table, colonne, type)
COLONNES_AJOUTEES = [
    ("offres", "exclusion", "TEXT"), ("entreprises", "exclusion", "TEXT"),
    ("entreprises", "ville", "TEXT"), ("entreprises", "categorie", "TEXT"),  # catégorie : PME, ETI, GE
    ("entreprises", "origine", "TEXT"),  # La bonne alternance ou annuaire des entreprises
    ("emails", "offres_alternance", "TEXT"),  # liste JSON : offres publiées sur le site de l'entreprise
    ("executions", "entreprises_preparees", "INTEGER"),
]


def migrer(connexion: sqlite3.Connection) -> None:
    """Ajoute aux bases existantes les colonnes apparues depuis (CREATE TABLE IF NOT EXISTS ne le fait pas)."""
    for table, colonne, type_sql in COLONNES_AJOUTEES:
        existantes = {ligne[1] for ligne in connexion.execute(f"PRAGMA table_info({table})")}
        if colonne not in existantes:
            connexion.execute(f"ALTER TABLE {table} ADD COLUMN {colonne} {type_sql}")
    connexion.commit()


def enregistrer(connexion: sqlite3.Connection, table: str, elements: list[dict], date_collecte: str) -> int:
    """Insère ou met à jour les éléments (upsert sur id). Renvoie le nombre de nouveaux éléments."""
    if not elements:
        return 0
    colonnes = list(elements[0]) + ["premiere_vue", "derniere_vue"]
    # Mise à jour de tout sauf id et premiere_vue : on garde la date de première apparition
    maj = ", ".join(f"{c} = excluded.{c}" for c in colonnes if c not in ("id", "premiere_vue"))
    requete = (
        f"INSERT INTO {table} ({', '.join(colonnes)}) "
        f"VALUES ({', '.join('?' for _ in colonnes)}) "
        f"ON CONFLICT(id) DO UPDATE SET {maj}"
    )
    lignes = [
        [json.dumps(v, ensure_ascii=False) if c in COLONNES_JSON else v for c, v in element.items()]
        + [date_collecte, date_collecte]
        for element in elements
    ]
    with connexion:  # transaction : tout est enregistré, ou rien en cas d'erreur
        connexion.executemany(requete, lignes)
    nouveaux = connexion.execute(f"SELECT COUNT(*) FROM {table} WHERE premiere_vue = ?", (date_collecte,))
    return nouveaux.fetchone()[0]


def inserer(connexion: sqlite3.Connection, table: str, ligne: dict) -> int:
    """Insère une ligne (listes converties en JSON) et renvoie son id."""
    colonnes = list(ligne)
    valeurs = [json.dumps(v, ensure_ascii=False) if c in COLONNES_JSON else v for c, v in ligne.items()]
    with connexion:
        curseur = connexion.execute(
            f"INSERT INTO {table} ({', '.join(colonnes)}) VALUES ({', '.join('?' for _ in colonnes)})", valeurs
        )
    return curseur.lastrowid
