"""Tests de la lettre et du CV adapté depuis le détail d'une offre. Claude n'est jamais appelé : de fausses fonctions
écrivent en base ce que Claude aurait produit, et les PDF sont des fichiers temporaires."""

from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src import bd
from src.documents import cv_modele, lettre
from src.ia.llm_client import ErreurLLM

# Une vieille collecte : ces offres ne deviennent jamais « la dernière collecte » des autres tests
VUE = "2020-01-01T00:00:00+00:00"


@pytest.fixture(autouse=True)
def profil(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Pour chaque test : un profil présent et un CV de profil temporaire, sans dépendre de mon vrai CV."""
    monkeypatch.setattr("api.routes.redaction.profil_en_cache", lambda: True)
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"CV du profil")
    monkeypatch.setattr("api.documents.CHEMIN_CV", cv)


def ajouter_offre(offre_id: str, entreprise: str) -> str:
    with closing(bd.connecter()) as c:
        offre = {"id": offre_id, "titre": "Alternance développeur", "entreprise": entreprise}
        bd.inserer(c, "offres", {**offre, "premiere_vue": VUE, "derniere_vue": VUE})
    return offre_id


def test_lettre(client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    offre_id = ajouter_offre("doc-lettre", "Qantev")
    chemin = tmp_path / "lettre.pdf"
    chemin.write_bytes(b"Lettre")

    def fausse_lettre(cible_id: str) -> lettre.Resultat:
        with closing(bd.connecter()) as c:
            ligne = {"objet": "Candidature", "paragraphes": ["Un", "Deux"], "date": bd.maintenant()}
            bd.inserer(c, "lettres_adaptees", {"offre_id": cible_id, "chemin_pdf": str(chemin), **ligne})
        return lettre.Resultat(str(chemin), "Candidature", None)

    monkeypatch.setattr("src.documents.lettre.adapter", fausse_lettre)
    # Rien encore : pas de lettre, ni de CV adapté
    assert client.get(f"/api/offres/{offre_id}/documents").json() == {"lettre": None, "cv": None}
    assert client.get(f"/api/offres/{offre_id}/lettre").json()["detail"] == "Aucune lettre rédigée pour cette offre."

    reponse = client.post(f"/api/offres/{offre_id}/lettre")

    assert reponse.status_code == 201
    assert (reponse.json()["paragraphes"], reponse.json()["alerte"]) == (["Un", "Deux"], None)
    documents = client.get(f"/api/offres/{offre_id}/documents").json()
    assert (documents["lettre"]["objet"], documents["lettre"]["pdf"], documents["cv"]) == ("Candidature", True, None)
    pdf = client.get(f"/api/offres/{offre_id}/lettre")
    assert pdf.content == b"Lettre"
    # Le nom du fichier vient de l'entreprise de l'offre, lu en base
    assert pdf.headers["content-disposition"].endswith('_LM_Qantev.pdf"')


def test_cv(client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    offre_id = ajouter_offre("doc-cv", "Predilife")
    sans_cv_adapte = ajouter_offre("doc-cv-profil", "Autre")
    changement = {"section": "Profil", "avant": "Étudiant", "apres": "Étudiant en BUT3", "pourquoi": "Plus précis"}
    chemin = tmp_path / "cv-adapte.pdf"
    chemin.write_bytes(b"CV adapte")

    def faux_cv(cible_id: str) -> None:
        with closing(bd.connecter()) as c:
            ligne = {"changements": [changement], "alertes": [], "conseil": None, "date": bd.maintenant()}
            bd.inserer(c, "cv_adaptes", {"offre_id": cible_id, "chemin_pdf": str(chemin), **ligne})

    monkeypatch.setattr("src.documents.cv_adapte.adapter", faux_cv)

    reponse = client.post(f"/api/offres/{offre_id}/cv")

    assert reponse.status_code == 201
    assert (reponse.json()["changements"], reponse.json()["versions"]) == ([changement], 1)
    assert client.get(f"/api/offres/{offre_id}/documents").json()["cv"]["changements"] == [changement]
    adapte = client.get(f"/api/offres/{offre_id}/cv")
    assert adapte.content == b"CV adapte"
    assert adapte.headers["content-disposition"].endswith('_CV_Predilife.pdf"')
    # Pas de CV adapté à cette offre : celui du profil
    assert client.get(f"/api/offres/{sans_cv_adapte}/cv").content == b"CV du profil"
    # Ni CV adapté, ni CV du profil : rien à joindre
    monkeypatch.setattr("api.documents.CHEMIN_CV", tmp_path / "absent.pdf")
    sans_cv = client.get(f"/api/offres/{sans_cv_adapte}/cv")
    assert (sans_cv.status_code, sans_cv.json()["detail"]) == (404, "Aucun CV à joindre : importe ton CV dans Profil.")


def test_conditions(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    offre_id = ajouter_offre("doc-conditions", "Conditions")

    def claude_en_panne(cible_id: str) -> None:
        raise ErreurLLM("Claude ne répond pas.")

    def sans_modele(cible_id: str) -> None:
        raise cv_modele.ErreurModele("Aucun modèle de CV : importe l'export HTML de ton CV (page Profil).")

    monkeypatch.setattr("src.documents.lettre.adapter", claude_en_panne)
    monkeypatch.setattr("src.documents.cv_adapte.adapter", sans_modele)

    for requete in (client.post, client.get):
        assert requete("/api/offres/inconnue/lettre").json()["detail"] == "Offre inconnue."
    assert client.post("/api/offres/inconnue/cv").status_code == 404
    assert client.get("/api/offres/inconnue/documents").status_code == 404
    assert client.get("/api/offres/inconnue/cv").status_code == 404
    assert client.post(f"/api/offres/{offre_id}/lettre").status_code == 502
    assert client.post(f"/api/offres/{offre_id}/cv").status_code == 409

    monkeypatch.setattr("api.routes.redaction.profil_en_cache", lambda: None)
    sans_profil = client.post(f"/api/offres/{offre_id}/lettre")

    assert sans_profil.status_code == 409
    assert sans_profil.json()["detail"].startswith("Importe ton CV dans Profil")
