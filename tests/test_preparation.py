"""Tests des routes de la préparation par Claude. Aucun ne lance Claude pour de vrai."""

from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from src import bd

# Même date que dans test_entreprises.py : lister_entreprises ne garde que les entreprises de la dernière collecte
COLLECTE = "2030-01-01T00:00:00+00:00"


@pytest.fixture(autouse=True)
def lancements(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Pour chaque test du fichier : un faux lancement, qui note l'appel au lieu de démarrer le processus de
    préparation (il ferait travailler Claude), et un profil présent."""
    appels: list[int] = []
    monkeypatch.setattr("api.routes.preparations.lancer_en_arriere_plan", lambda: appels.append(1))
    monkeypatch.setattr("api.routes.preparations.profil_en_cache", lambda: True)
    return appels


def test_preparer_en_plus(client: TestClient, lancements: list[int]) -> None:
    with closing(bd.connecter()) as c:
        # Six entreprises de 50 à 99 salariés, à 0,1 km, 0,2 km... ; une petite, plus proche, qui n'est pas choisie
        entreprises = [
            {"id": f"prep-{rang}", "nom": f"Prep {rang}", "distance_km": rang / 10, "taille": "50-99"}
            for rang in range(1, 7)
        ]
        entreprises.append({"id": "prep-petite", "nom": "Petite", "distance_km": 0.05, "taille": "10-19"})
        bd.enregistrer(c, "entreprises", entreprises, COLLECTE)

    reponse = client.post("/api/preparation", json={"nombre": 5})

    assert reponse.status_code == 202
    assert reponse.json()["en_attente"] == 5
    assert lancements == [1]
    with closing(bd.connecter()) as c:
        en_file = [e["id"] for e in entreprises if bd.statut_preparation(c, e["id"]) == "en attente"]
    assert en_file == ["prep-1", "prep-2", "prep-3", "prep-4", "prep-5"]
    assert client.get("/api/preparation").json() == reponse.json()


def test_nombre_borne(client: TestClient, lancements: list[int]) -> None:
    assert client.post("/api/preparation", json={"nombre": 50}).status_code == 422
    assert lancements == []


def test_rien_a_preparer(client: TestClient, monkeypatch: pytest.MonkeyPatch, lancements: list[int]) -> None:
    monkeypatch.setattr("api.routes.preparations.selection_automatique", lambda c, nombre: [])

    reponse = client.post("/api/preparation", json={"nombre": 5})

    assert reponse.status_code == 409
    assert reponse.json()["detail"].startswith("Aucune entreprise de 50 salariés et plus à préparer")
    assert lancements == []


def test_sans_profil(client: TestClient, monkeypatch: pytest.MonkeyPatch, lancements: list[int]) -> None:
    monkeypatch.setattr("api.routes.preparations.profil_en_cache", lambda: None)

    assert client.post("/api/preparation", json={"nombre": 5}).status_code == 409
    assert client.post("/api/preparation/reprise").status_code == 409
    assert lancements == []


def test_reprise(client: TestClient, lancements: list[int]) -> None:
    assert client.post("/api/preparation/reprise").status_code == 202
    assert lancements == [1]


def test_etat(client: TestClient) -> None:
    with closing(bd.connecter()) as c:
        bd.enregistrer(
            c,
            "entreprises",
            [
                {"id": "etat-1", "nom": "En cours", "distance_km": 50.0},
                {"id": "etat-2", "nom": "Reportee", "distance_km": 51.0},
            ],
            COLLECTE,
        )
        bd.demander_preparations(c, ["etat-1", "etat-2"])
        bd.changer_preparation(c, "etat-1", "en cours")
        bd.changer_preparation(c, "etat-2", "en attente", "Reportée : limite atteinte")
    avant = client.get("/api/preparation").json()

    with closing(bd.connecter()) as c:
        bd.changer_preparation(c, "etat-1", "prête")
    apres = client.get("/api/preparation").json()

    assert avant["en_cours"] == "En cours"
    assert avant["raison_attente"] == "Reportée : limite atteinte"
    # Une préparation finie : la page sait qu'il faut relire la file
    assert apres["en_cours"] is None
    assert apres["terminees"] == avant["terminees"] + 1
