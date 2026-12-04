"""Configuration commune des tests : une base vide et temporaire, jamais data/alternance.db.

ALTERNANCE_DB doit être défini avant le premier import de src : src/config.py lit ce chemin au chargement.
pytest charge ce fichier avant les modules de test, d'où l'affectation au niveau du module plutôt que dans une fixture.
"""

import os
import tempfile
from pathlib import Path

import pytest

os.environ["ALTERNANCE_DB"] = str(Path(tempfile.mkdtemp(prefix="alternance-tests-")) / "test.db")

from fastapi.testclient import TestClient  # noqa: E402  (après ALTERNANCE_DB, voir plus haut)

from api.main import app  # noqa: E402


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
