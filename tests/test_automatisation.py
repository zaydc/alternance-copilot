"""Tests de l'automatisation : aucun appel réseau, la collecte et le Planificateur de tâches sont simulés."""

from contextlib import closing

import httpx
import pytest
from fastapi.testclient import TestClient

from api.routes.automatisation import verrou_collecte
from src import bd

BILAN = {
    "date": "2030-01-02T07:00:00+00:00",
    "offres": 300,
    "offres_france_travail": 80,
    "offres_sites": 120,
    "offres_par_site": {"Apec": 40},
    "nouvelles_offres": 25,
    "entreprises": 90,
    "entreprises_annuaire": 30,
    "nouvelles_entreprises": 4,
    "avertissement": None,
}


@pytest.fixture(autouse=True)
def tache(monkeypatch: pytest.MonkeyPatch) -> None:
    # schtasks n'existe que sous Windows, et la CI tourne sous Linux
    monkeypatch.setattr("src.automatisation.tache_planifiee_active", lambda: True)


def test_etat(client: TestClient) -> None:
    with closing(bd.connecter()) as c:
        bd.enregistrer_execution(
            c,
            {
                "origine": "planifiée",
                "nouvelles_offres": 12,
                "offres_notees": None,
                "entreprises_preparees": 3,
                "erreur": "Notation reportée : limite atteinte",
            },
        )
        # Une offre vue maintenant : la base de test a au moins une collecte (même méthode que test_offres.py)
        maintenant = bd.maintenant()
        offre = {"id": "offre-automatisation", "titre": "Développeur", "entreprise": "ika"}
        bd.inserer(c, "offres", {**offre, "premiere_vue": maintenant, "derniere_vue": maintenant})
        derniere_collecte = bd.derniere_collecte(c)

    etat = client.get("/api/automatisation").json()

    assert etat["tache_active"] is True
    assert etat["jours_notation"] == ["lundi", "mercredi", "vendredi"]
    assert (etat["stock_cible"], etat["preparations_max_jour"]) == (10, 20)
    assert derniere_collecte is not None
    assert etat["derniere_collecte"] == derniere_collecte
    execution = etat["derniere_execution"]
    assert (execution["origine"], execution["nouvelles_offres"], execution["offres_notees"]) == ("planifiée", 12, None)
    assert execution["erreur"] == "Notation reportée : limite atteinte"


def test_collecter(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.offres.collecte.collecter", lambda: BILAN)

    reponse = client.post("/api/collecte")

    assert reponse.status_code == 200
    # Le détail par source reste dans le journal : la page n'en affiche que le bilan
    assert reponse.json() == {
        "offres": 300,
        "offres_sites": 120,
        "nouvelles_offres": 25,
        "entreprises": 90,
        "nouvelles_entreprises": 4,
        "avertissement": None,
    }


def test_collecte_echouee(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def injoignable() -> dict:
        raise httpx.ConnectError("Pas de réseau")

    monkeypatch.setattr("src.offres.collecte.collecter", injoignable)

    reponse = client.post("/api/collecte")

    assert reponse.status_code == 502
    assert reponse.json()["detail"] == "Échec de la collecte : Pas de réseau"
    # Le verrou est rendu malgré l'erreur : la collecte peut être relancée
    monkeypatch.setattr("src.offres.collecte.collecter", lambda: BILAN)
    assert client.post("/api/collecte").status_code == 200


def test_une_collecte_a_la_fois(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    appels = []
    monkeypatch.setattr("src.offres.collecte.collecter", lambda: appels.append(1) or BILAN)

    # Une collecte déjà en cours (le verrou est pris), comme après un premier clic
    assert verrou_collecte.acquire(blocking=False)
    try:
        reponse = client.post("/api/collecte")
    finally:
        verrou_collecte.release()

    assert reponse.status_code == 409
    assert reponse.json()["detail"] == "Une collecte est déjà en cours."
    assert appels == []
