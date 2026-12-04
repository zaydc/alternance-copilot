"""Historique des exécutions automatiques (tâche planifiée ou ouverture de l'application)."""

import sqlite3

from src.bd.connexion import inserer, maintenant


def enregistrer_execution(connexion: sqlite3.Connection, execution: dict) -> int:
    return inserer(connexion, "executions", {"date": maintenant(), **execution})


def derniere_execution(connexion: sqlite3.Connection) -> sqlite3.Row | None:
    return connexion.execute("SELECT * FROM executions ORDER BY id DESC LIMIT 1").fetchone()
