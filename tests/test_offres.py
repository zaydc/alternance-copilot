"""Tests de la route /api/offres."""

from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from src import bd
from src.ia.llm_client import ErreurLLM


def test_offres_sans_profil(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.routes.offres.profil_en_cache", lambda: None)

    reponse = client.get("/api/offres")

    assert reponse.status_code == 409
    assert "importe ton CV" in reponse.json()["detail"]


def test_offres_periode_trop_longue(client: TestClient) -> None:
    reponse = client.get("/api/offres?jours=30")

    assert reponse.status_code == 422


def ajouter_offre(offre_id: str) -> None:
    """Une offre minimale dans la base de test, avec seulement les colonnes obligatoires."""
    with closing(bd.connecter()) as c:
        maintenant = bd.maintenant()
        bd.inserer(
            c,
            "offres",
            {
                "id": offre_id,
                "titre": "Développeur React",
                "entreprise": "ika",
                "premiere_vue": maintenant,
                "derniere_vue": maintenant,
            },
        )


def test_postuler(client: TestClient) -> None:
    ajouter_offre("offre-postuler")

    reponse = client.post("/api/offres/offre-postuler/candidature")

    assert reponse.status_code == 201
    assert reponse.json()["statut"] == "envoyée"


def test_postuler_deux_fois(client: TestClient) -> None:
    ajouter_offre("offre-deux-fois")
    client.post("/api/offres/offre-deux-fois/candidature")

    reponse = client.post("/api/offres/offre-deux-fois/candidature")

    assert reponse.status_code == 409


def test_postuler_offre_inconnue(client: TestClient) -> None:
    reponse = client.post("/api/offres/inconnue/candidature")

    assert reponse.status_code == 404
    assert reponse.json()["detail"] == "Offre inconnue."


def test_noter(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.routes.offres.profil_en_cache", lambda: ({}, "empreinte"))
    monkeypatch.setattr("api.routes.offres.notation.noter_offres", lambda: 2)

    reponse = client.post("/api/offres/notation")

    assert reponse.status_code == 200
    assert reponse.json() == {"notees": 2}


def test_noter_claude_en_echec(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def echec() -> int:
        raise ErreurLLM("Quota Claude dépassé.")

    monkeypatch.setattr("api.routes.offres.profil_en_cache", lambda: ({}, "empreinte"))
    monkeypatch.setattr("api.routes.offres.notation.noter_offres", echec)

    reponse = client.post("/api/offres/notation")

    assert reponse.status_code == 502
    assert reponse.json()["detail"] == "Quota Claude dépassé."
    # Le verrou est rendu même après une erreur : on peut relancer la notation
    monkeypatch.setattr("api.routes.offres.notation.noter_offres", lambda: 0)
    assert client.post("/api/offres/notation").status_code == 200
