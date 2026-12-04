"""Chemins partagés par tout le programme : un seul endroit à modifier si un dossier change de place."""

import os
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_DATA = RACINE / "data"  # CV, base, documents générés, journaux : jamais dans Git
CHEMIN_ENV = RACINE / ".env"

# ALTERNANCE_DB permet d'utiliser une autre base (tests, démo) sans toucher aux vraies données.
# Lu une seule fois, à l'import : le définir avant le premier import de src.
CHEMIN_BASE = Path(os.environ.get("ALTERNANCE_DB") or DOSSIER_DATA / "alternance.db")
