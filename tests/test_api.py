"""Tests de l'API : chaque route répond, au format annoncé par son schéma."""

from fastapi.testclient import TestClient


def test_sante(client: TestClient) -> None:
    reponse = client.get("/api/sante")
    assert reponse.status_code == 200
    assert reponse.json() == {"statut": "ok"}


def test_compteurs_base_vide(client: TestClient) -> None:
    reponse = client.get("/api/compteurs")
    assert reponse.status_code == 200
    assert reponse.json() == {"a_envoyer": 0, "a_relancer": 0}


def test_schema_openapi_publie(client: TestClient) -> None:
    """Le frontend génère ses types depuis ce schéma : il doit rester accessible sous /api."""
    chemins = client.get("/api/openapi.json").json()["paths"]
    assert {"/api/sante", "/api/compteurs"} <= chemins.keys()
