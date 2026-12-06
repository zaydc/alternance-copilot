"""Tests des outils de la fiche : lettre, CV adapté, email refait. Claude n'est jamais appelé : de fausses
fonctions écrivent en base ce que Claude aurait produit."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.routes.redaction import verrou_redaction
from src import bd
from src.documents import cv_modele, lettre
from src.ia.llm_client import ErreurLLM

# Même date que dans test_entreprises.py : lister_entreprises ne garde que les entreprises de la dernière collecte
COLLECTE = "2030-01-01T00:00:00+00:00"


@pytest.fixture(autouse=True)
def profil(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pour chaque test du fichier : un profil présent, sans dépendre de mon vrai CV."""
    monkeypatch.setattr("api.routes.redaction.profil_en_cache", lambda: True)


def ajouter_entreprise(nom: str, distance_km: float, preparee: bool = True) -> str:
    """Une entreprise et, si elle est préparée, l'email que Claude a rédigé. À 95 km et plus : loin des entreprises
    que la sélection automatique de test_preparation.py doit choisir."""
    entreprise_id = f"redac-{nom.lower().replace(' ', '-')}"
    with closing(bd.connecter()) as c:
        bd.enregistrer(c, "entreprises", [{"id": entreprise_id, "nom": nom, "distance_km": distance_km}], COLLECTE)
        if preparee:
            email = {"objet": "Premier objet", "corps": "Madame, Monsieur,", "personnalise": 1}
            bd.enregistrer_email(c, {"entreprise_id": entreprise_id, "date": bd.maintenant(), **email})
    return entreprise_id


def test_rediger_lettre(client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    entreprise_id = ajouter_entreprise("Lettre", 95.0)
    chemin = tmp_path / "lettre.pdf"
    chemin.write_bytes(b"Lettre")

    def fausse_lettre(cible_id: str) -> lettre.Resultat:
        with closing(bd.connecter()) as c:
            ligne = {"objet": "Candidature", "paragraphes": ["Un", "Deux"], "date": bd.maintenant()}
            bd.inserer(c, "lettres_adaptees", {"offre_id": cible_id, "chemin_pdf": str(chemin), **ligne})
        return lettre.Resultat(str(chemin), "Candidature", "La lettre fait plus d'une page.")

    monkeypatch.setattr("src.documents.lettre.adapter", fausse_lettre)

    reponse = client.post(f"/api/entreprises/{entreprise_id}/lettre")

    assert reponse.status_code == 201
    assert reponse.json() == {
        "objet": "Candidature",
        "paragraphes": ["Un", "Deux"],
        "date": reponse.json()["date"],
        "versions": 1,
        "pdf": True,
        "alerte": "La lettre fait plus d'une page.",
    }
    # La fiche la montre aussi, sans l'alerte qui n'est donnée qu'à la rédaction
    fiche = client.get(f"/api/entreprises/{entreprise_id}").json()
    assert fiche["lettre_redigee"]["paragraphes"] == ["Un", "Deux"]
    assert fiche["lettre_redigee"]["alerte"] is None


def test_adapter_cv(client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    entreprise_id = ajouter_entreprise("CV", 95.5)
    changement = {"section": "Profil", "avant": "Étudiant", "apres": "Étudiant en BUT3", "pourquoi": "Plus précis"}

    def faux_cv(cible_id: str) -> None:
        with closing(bd.connecter()) as c:
            ligne = {"changements": [changement], "alertes": ["Liste annulée"], "conseil": "Relis-le"}
            chemin = str(tmp_path / "absent.pdf")  # PDF supprimé depuis : la page proposera de le regénérer
            bd.inserer(c, "cv_adaptes", {"offre_id": cible_id, "chemin_pdf": chemin, "date": bd.maintenant(), **ligne})

    monkeypatch.setattr("src.documents.cv_adapte.adapter", faux_cv)

    reponse = client.post(f"/api/entreprises/{entreprise_id}/cv")

    assert reponse.status_code == 201
    cv = reponse.json()
    assert (cv["changements"], cv["alertes"], cv["conseil"]) == ([changement], ["Liste annulée"], "Relis-le")
    assert (cv["versions"], cv["pdf"]) == (1, False)


def test_cv_sans_modele(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    entreprise_id = ajouter_entreprise("CV sans modele", 96.0)

    def sans_modele(cible_id: str) -> None:
        raise cv_modele.ErreurModele("Aucun modèle de CV : importe l'export HTML de ton CV (page Profil).")

    monkeypatch.setattr("src.documents.cv_adapte.adapter", sans_modele)

    reponse = client.post(f"/api/entreprises/{entreprise_id}/cv")

    assert reponse.status_code == 409
    assert reponse.json()["detail"].startswith("Aucun modèle de CV")


def test_refaire_email(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    entreprise_id = ajouter_entreprise("Email refait", 96.5)

    def faux_email(c, entreprise) -> None:
        # Les dates sont à la seconde : une minute plus tard, comme après le vrai travail de Claude (1 à 2 min)
        date = (datetime.now(UTC) + timedelta(minutes=1)).isoformat(timespec="seconds")
        email = {"objet": "Nouvel objet", "corps": "Bonjour,", "personnalise": 1}
        bd.enregistrer_email(c, {"entreprise_id": entreprise["id"], "date": date, **email})

    monkeypatch.setattr("src.candidatures.candidature.rediger_email", faux_email)

    reponse = client.post(f"/api/entreprises/{entreprise_id}/email")

    assert reponse.status_code == 201
    # Le dossier renvoyé est celui du nouvel email
    assert reponse.json()["objet"] == "Nouvel objet"
    assert client.get(f"/api/entreprises/{entreprise_id}").json()["versions_email"] == 2


def test_conditions(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    preparee = ajouter_entreprise("Conditions", 97.0)
    pas_preparee = ajouter_entreprise("Pas preparee redac", 97.5, preparee=False)

    def claude_en_panne(cible_id: str) -> None:
        raise ErreurLLM("Claude ne répond pas.")

    monkeypatch.setattr("src.documents.lettre.adapter", claude_en_panne)

    assert client.post("/api/entreprises/inconnue/lettre").status_code == 404
    # Pas encore d'email : rien sur quoi s'appuyer
    assert client.post(f"/api/entreprises/{pas_preparee}/lettre").status_code == 409
    # Une erreur de Claude : 502, et le verrou est rendu (la requête suivante n'est pas bloquée)
    assert client.post(f"/api/entreprises/{preparee}/lettre").status_code == 502
    assert client.post(f"/api/entreprises/{preparee}/lettre").status_code == 502

    # Claude rédige déjà un autre document
    with verrou_redaction:
        reponse = client.post(f"/api/entreprises/{preparee}/lettre")
    assert reponse.status_code == 409
    assert reponse.json()["detail"] == "Claude rédige déjà un document : attends qu'il ait fini."


def test_sans_profil(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    entreprise_id = ajouter_entreprise("Sans profil redac", 98.0)
    monkeypatch.setattr("api.routes.redaction.profil_en_cache", lambda: None)

    reponse = client.post(f"/api/entreprises/{entreprise_id}/email")

    assert reponse.status_code == 409
    assert reponse.json()["detail"].startswith("Importe ton CV dans Profil")
