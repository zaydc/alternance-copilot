"""Accès à la base SQLite depuis les routes."""

import sqlite3
from contextlib import closing

from src import bd


def ouvrir_base() -> closing[sqlite3.Connection]:
    """Une connexion par requête, ouverte et fermée dans la route elle-même.

    Pas de dépendance FastAPI (Depends) ici : FastAPI peut exécuter la dépendance et la route dans deux threads
    différents, et une connexion sqlite3 refuse d'être utilisée hors du thread qui l'a créée.
    """
    return closing(bd.connecter())
