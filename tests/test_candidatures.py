"""Tests de la route /api/candidatures."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from src import bd


def ajouter_candidature(nom: str, il_y_a_jours: int = 0) -> int:
    """Une candidature par email, envoyée il y a `il_y_a_jours` jours et restée sans réponse."""
    date = (datetime.now(UTC) - timedelta(days=il_y_a_jours)).isoformat(timespec="seconds")
    with closing(bd.connecter()) as c:
        candidature_id = bd.enregistrer_candidature(c, {"nom": nom, "destinataire": "rh@exemple.fr", "canal": "email"})
        with c:
            c.execute(
                "UPDATE candidatures SET date_envoi = ?, derniere_action = ? WHERE id = ?", (date, date, candidature_id)
            )
    return candidature_id


def test_candidatures(client: TestClient) -> None:
    ajouter_candidature("ika (récente)")
    ajouter_candidature("Cegedim (sans réponse depuis 10 jours)", il_y_a_jours=10)

    reponse = client.get("/api/candidatures")

    assert reponse.status_code == 200
    par_nom = {x["nom"]: x for x in reponse.json()}
    assert par_nom["ika (récente)"]["a_relancer"] is False
    assert par_nom["Cegedim (sans réponse depuis 10 jours)"]["a_relancer"] is True
    assert par_nom["Cegedim (sans réponse depuis 10 jours)"]["statut"] == "envoyée"
    # Les plus récentes d'abord
    noms = [x["nom"] for x in reponse.json()]
    assert noms.index("ika (récente)") < noms.index("Cegedim (sans réponse depuis 10 jours)")


def test_changer_statut(client: TestClient) -> None:
    candidature_id = ajouter_candidature("Arenametrix (refus)", il_y_a_jours=10)

    reponse = client.patch(f"/api/candidatures/{candidature_id}", json={"statut": "refus"})

    assert reponse.status_code == 200
    assert reponse.json()["statut"] == "refus"
    # Sans réponse depuis 10 jours, elle était à relancer ; après un refus, plus de relance
    assert reponse.json()["a_relancer"] is False


def test_changer_statut_inconnu(client: TestClient) -> None:
    candidature_id = ajouter_candidature("Cegedim (statut inventé)")

    reponse = client.patch(f"/api/candidatures/{candidature_id}", json={"statut": "acceptée"})

    assert reponse.status_code == 422


def test_changer_statut_candidature_inconnue(client: TestClient) -> None:
    reponse = client.patch("/api/candidatures/999999", json={"statut": "refus"})

    assert reponse.status_code == 404
    assert reponse.json()["detail"] == "Candidature inconnue."


def ajouter_relance(connexion: sqlite3.Connection, candidature: sqlite3.Row) -> int:
    """Une relance rédigée, pas encore envoyée : remplace Claude (même signature que relance.rediger_relance)."""
    return bd.inserer(
        connexion,
        "relances",
        {
            "candidature_id": candidature["id"],
            "objet": "Re : candidature",
            "corps": "Bonjour, je me permets de vous relancer.",
            "date_redaction": bd.maintenant(),
        },
    )


def test_rediger_relance(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    candidature_id = ajouter_candidature("Hellowork (relance à rédiger)", il_y_a_jours=10)
    monkeypatch.setattr("api.routes.candidatures.relance.rediger_relance", ajouter_relance)

    reponse = client.post(f"/api/candidatures/{candidature_id}/relance")

    assert reponse.status_code == 200
    assert reponse.json()["relance"]["objet"] == "Re : candidature"
    assert reponse.json()["relance"]["corps"].startswith("Bonjour, je me permets de vous relancer.")


def test_rediger_relance_pas_due(client: TestClient) -> None:
    candidature_id = ajouter_candidature("Doctolib (envoyée aujourd'hui)")

    reponse = client.post(f"/api/candidatures/{candidature_id}/relance")

    assert reponse.status_code == 409


def test_relance_envoyee(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    candidature_id = ajouter_candidature("Qonto (relance envoyée)", il_y_a_jours=10)
    monkeypatch.setattr("api.routes.candidatures.relance.rediger_relance", ajouter_relance)
    client.post(f"/api/candidatures/{candidature_id}/relance")

    reponse = client.post(f"/api/candidatures/{candidature_id}/relance/envoi")

    assert reponse.status_code == 200
    assert reponse.json()["statut"] == "relancée"
    assert reponse.json()["nb_relances"] == 1
    # La prochaine relance ne sera due que dans 7 jours
    assert reponse.json()["a_relancer"] is False
    assert reponse.json()["relance"] is None


def test_relance_envoyee_sans_relance_redigee(client: TestClient) -> None:
    candidature_id = ajouter_candidature("Alan (rien de rédigé)", il_y_a_jours=10)

    reponse = client.post(f"/api/candidatures/{candidature_id}/relance/envoi")

    assert reponse.status_code == 409
