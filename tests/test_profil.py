"""Tests de la page Profil. Tous les fichiers sont temporaires (jamais data/), et Claude est simulé."""

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.candidat.profil import Profil
from src.ia.llm_client import ErreurLLM

PROFIL = Profil(
    titre_recherche="Développeur full stack (alternance)",
    formation="BUT Informatique, 3e année",
    niveau_diplome=6,
    rythme_alternance="1 semaine / 1 semaine",
    competences={"Langages": ["Python", "TypeScript"]},
    experiences=[],
    projets=[],
    langues=["Anglais B2"],
    points_forts=["Rigueur"],
)


def pdf_texte(texte: str) -> bytes:
    """Un vrai PDF d'une page avec ce texte : la lecture du CV (pypdf) est testée pour de vrai."""
    flux = f"BT /F1 12 Tf 72 720 Td ({texte}) Tj ET".encode()
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(flux)).encode() + b" >>\nstream\n" + flux + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    sortie = io.BytesIO()
    sortie.write(b"%PDF-1.4\n")
    positions = []
    for numero, objet in enumerate(objets, 1):
        positions.append(sortie.tell())
        sortie.write(f"{numero} 0 obj\n".encode() + objet + b"\nendobj\n")
    debut_xref = sortie.tell()
    sortie.write(f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode())
    for position in positions:
        sortie.write(f"{position:010d} 00000 n \n".encode())
    sortie.write(f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{debut_xref}\n%%EOF\n".encode())
    return sortie.getvalue()


class FauxClaude:
    """Remplace l'appel à Claude de l'extraction : renvoie PROFIL, ou l'erreur donnée, et compte les appels."""

    def __init__(self) -> None:
        self.appels = 0
        self.erreur: Exception | None = None

    def __call__(self, prompt: str, systeme: str, modele: type, effort: str = "medium") -> Profil:
        self.appels += 1
        if self.erreur:
            raise self.erreur
        return PROFIL


@pytest.fixture(autouse=True)
def claude(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FauxClaude:
    """Pour chaque test : des fichiers temporaires à la place de data/, et Claude simulé."""
    monkeypatch.setattr("api.routes.profil.CHEMIN_CV", tmp_path / "cv.pdf")
    monkeypatch.setattr("api.routes.profil.CHEMIN_SIGNATURE", tmp_path / "signature.txt")
    monkeypatch.setattr("api.routes.profil.CHEMIN_MODELE", tmp_path / "cv_modele.html")
    monkeypatch.setattr("src.candidat.profil.CHEMIN_PROFIL", tmp_path / "profil.json")
    monkeypatch.setattr("src.candidat.profil.CHEMIN_COMPLEMENTS", tmp_path / "complements.md")
    faux = FauxClaude()
    monkeypatch.setattr("src.candidat.profil.generer_json", faux)
    return faux


def importer(client: TestClient, contenu: bytes, nom: str = "cv.pdf"):
    # Comme le navigateur : un formulaire multipart, avec le fichier dans le champ « fichier »
    return client.put("/api/profil/cv", files={"fichier": (nom, contenu, "application/pdf")})


def test_sans_cv(client: TestClient) -> None:
    assert client.get("/api/profil").json() == {
        "cv": False,
        "profil": None,
        "complements": "",
        "signature": "",
        "modele_cv": False,
    }
    assert client.post("/api/profil/extraction").status_code == 409


def test_importer_cv(client: TestClient, claude: FauxClaude, tmp_path: Path) -> None:
    reponse = importer(client, pdf_texte("Developpeur full stack"))

    assert reponse.status_code == 200
    assert reponse.json()["cv"] is True
    assert reponse.json()["profil"]["titre_recherche"] == "Développeur full stack (alternance)"
    assert (tmp_path / "cv.pdf").read_bytes().startswith(b"%PDF")
    # Le profil est gardé avec l'empreinte du CV : relire ne rappelle pas Claude
    assert client.get("/api/profil").json()["profil"]["competences"] == {"Langages": ["Python", "TypeScript"]}
    importer(client, pdf_texte("Developpeur full stack"))
    assert claude.appels == 1
    # Un autre CV : Claude le lit
    importer(client, pdf_texte("Data scientist"))
    assert claude.appels == 2


def test_cv_refuse(client: TestClient, tmp_path: Path) -> None:
    importer(client, pdf_texte("Mon vrai CV"))

    pas_un_pdf = importer(client, b"Bonjour", nom="cv.txt")
    sans_texte = importer(client, pdf_texte(""))
    trop_lourd = importer(client, b"%PDF" + b"0" * (5 * 1024 * 1024))

    assert pas_un_pdf.status_code == 422
    assert pas_un_pdf.json()["detail"] == "Ce fichier n'est pas un PDF."
    assert sans_texte.status_code == 422
    assert sans_texte.json()["detail"].startswith("Aucun texte lisible dans ce PDF")
    assert trop_lourd.status_code == 413
    # Un fichier refusé ne remplace pas le CV, et ne laisse rien derrière lui
    assert (tmp_path / "cv.pdf").read_bytes() == pdf_texte("Mon vrai CV")
    assert not (tmp_path / "cv.import.pdf").exists()


def test_extraction_echouee(client: TestClient, claude: FauxClaude) -> None:
    claude.erreur = ErreurLLM("Claude ne répond pas.")

    reponse = importer(client, pdf_texte("Developpeur"))

    # Le CV est bien importé ; seule sa lecture a échoué
    assert reponse.status_code == 502
    assert reponse.json()["detail"] == "CV importé, mais pas encore lu : Claude ne répond pas."
    assert client.get("/api/profil").json()["cv"] is True
    assert client.get("/api/profil").json()["profil"] is None

    claude.erreur = None
    relance = client.post("/api/profil/extraction")

    assert relance.status_code == 200
    assert relance.json()["profil"]["titre_recherche"] == "Développeur full stack (alternance)"


def test_complements_et_signature(client: TestClient, tmp_path: Path) -> None:
    complements = client.put("/api/profil/complements", json={"texte": "Je reprends PathoCollab cette année."})
    signature = client.put("/api/profil/signature", json={"texte": "  Jeanne Martin\n06 00 00 00 00  "})

    assert complements.json()["complements"] == "Je reprends PathoCollab cette année."
    assert signature.json()["signature"] == "Jeanne Martin\n06 00 00 00 00"
    assert (tmp_path / "signature.txt").read_text(encoding="utf-8") == "Jeanne Martin\n06 00 00 00 00\n"
    assert client.put("/api/profil/signature", json={"texte": "x" * 10_001}).status_code == 422


def test_modele(client: TestClient, tmp_path: Path) -> None:
    # Un export Claude Design réduit au minimum : un manifeste (les ressources) et le modèle de la page
    page = "<html><head></head><body>Mon CV</body></html>"
    export = (
        f'<script type="__bundler/manifest">{{}}</script><script type="__bundler/template">{json.dumps(page)}</script>'
    )

    refuse = client.put("/api/profil/modele", files={"fichier": ("cv.html", b"<html>Autre</html>", "text/html")})
    accepte = client.put("/api/profil/modele", files={"fichier": ("cv.html", export.encode(), "text/html")})

    assert refuse.status_code == 422
    assert refuse.json()["detail"].startswith("Ce fichier n'est pas un export Claude Design")
    assert accepte.json()["modele_cv"] is True
    assert "Mon CV" in (tmp_path / "cv_modele.html").read_text(encoding="utf-8")
