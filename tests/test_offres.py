"""Tests de la route /api/offres."""

import pytest
from fastapi.testclient import TestClient


def test_offres_sans_profil(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.routes.offres.profil_en_cache", lambda: None)

    reponse = client.get("/api/offres")

    assert reponse.status_code == 409
    assert "importe ton CV" in reponse.json()["detail"]


def test_offres_periode_trop_longue(client: TestClient) -> None:
    reponse = client.get("/api/offres?jours=30")

    assert reponse.status_code == 422
