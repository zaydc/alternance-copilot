"""Tests des routes des candidatures spontanées."""

from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src import bd

# Même date de collecte pour toutes : lister_entreprises ne garde que les entreprises de la dernière collecte
COLLECTE = "2030-01-01T00:00:00+00:00"


def ajouter_entreprise(nom: str, distance_km: float, email: dict | None = None) -> str:
    """Une entreprise collectée et, si `email` est donné, la candidature que Claude a préparée pour elle."""
    entreprise_id = f"test-{nom.lower().replace(' ', '-')}"
    with closing(bd.connecter()) as c:
        bd.enregistrer(c, "entreprises", [{"id": entreprise_id, "nom": nom, "distance_km": distance_km}], COLLECTE)
        if email is not None:
            preparee = {"objet": "Candidature spontanée", "corps": "Madame, Monsieur,", "personnalise": 1}
            bd.enregistrer_email(c, {"entreprise_id": entreprise_id, "date": bd.maintenant(), **preparee, **email})
    return entreprise_id


def test_a_envoyer(client: TestClient) -> None:
    ajouter_entreprise("Sans site", 2.0, {})
    ajouter_entreprise("Carrieres", 5.0, {"page_carrieres": "https://carrieres.fr/emplois"})
    publiee = {
        "adresse": "recrutement@publiee.fr",
        "usage": "recrutement",
        "verifiee": True,
        "source": "https://publiee.fr",
    }
    # Adresse sûre et site : l'email passe avant
    ajouter_entreprise("Publiee", 9.0, {"emails_publics": [publiee], "site_web": "https://publiee.fr"})
    ajouter_entreprise("Pas preparee", 1.0)
    ecartee = ajouter_entreprise("Ecartee", 1.5, {})
    with closing(bd.connecter()) as c:
        bd.ecarter_entreprises(c, [ecartee])

    reponse = client.get("/api/a-envoyer")

    assert reponse.status_code == 200
    # La base est partagée par tous les fichiers de tests : on ne regarde que les entreprises de ce test
    mes_entreprises = {"Publiee", "Carrieres", "Sans site", "Pas preparee", "Ecartee"}
    dossiers = [d for d in reponse.json() if d["nom"] in mes_entreprises]
    # Le canal le plus rapide d'abord, même pour une entreprise plus lointaine ; ni l'écartée ni la non préparée
    assert [(d["nom"], d["canal"]) for d in dossiers] == [
        ("Publiee", "email"),
        ("Carrieres", "site"),
        ("Sans site", "contact"),
    ]
    assert dossiers[0]["adresses"][0]["adresse"] == "recrutement@publiee.fr"
    assert dossiers[0]["adresses"][0]["sure"] is True


def noms_a_envoyer(client: TestClient) -> list[str]:
    return [d["nom"] for d in client.get("/api/a-envoyer").json()]


def test_enregistrer_candidature(client: TestClient) -> None:
    entreprise_id = ajouter_entreprise("Postulee", 3.0, {"site_web": "https://postulee.fr"})
    candidature = {"canal": "formulaire", "destinataire": "formulaire du site"}

    reponse = client.post(f"/api/entreprises/{entreprise_id}/candidature", json=candidature)

    assert reponse.status_code == 201
    assert reponse.json()["statut"] == "envoyée"
    # Enregistrée : elle sort de la file
    assert "Postulee" not in noms_a_envoyer(client)
    # Une deuxième fois au même destinataire : refusé
    assert client.post(f"/api/entreprises/{entreprise_id}/candidature", json=candidature).status_code == 409


def test_enregistrer_candidature_entreprise_inconnue(client: TestClient) -> None:
    candidature = {"canal": "formulaire", "destinataire": "formulaire du site"}

    reponse = client.post("/api/entreprises/inconnue/candidature", json=candidature)

    assert reponse.status_code == 404


def test_ecarter(client: TestClient) -> None:
    ajouter_entreprise("A ecarter", 4.0, {"site_web": "https://ecarter.fr"})
    assert "A ecarter" in noms_a_envoyer(client)

    reponse = client.post("/api/entreprises/ecartees", json={"entreprise_ids": ["test-a-ecarter"]})

    assert reponse.status_code == 204
    assert "A ecarter" not in noms_a_envoyer(client)


def test_message_pret_a_partir(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.routes.entreprises.lire_signature", lambda: "Signature")
    entreprise_id = ajouter_entreprise("Trouvee", 6.0, {"corps": "Madame, Monsieur,\n\nJe candidate."})
    # Une adresse trouvée par un annuaire (Hunter), avec le nom de la personne
    trouvee = {"email": "jeanne.martin@trouvee.fr", "first_name": "Jeanne", "last_name": "Martin", "position": "CTO"}
    with closing(bd.connecter()) as c:
        bd.enregistrer_hunter(c, f"{entreprise_id}|personne|jeanne", {**trouvee, "verification": {"status": "valid"}})

    dossier = next(d for d in client.get("/api/a-envoyer").json() if d["nom"] == "Trouvee")

    assert dossier["canal"] == "email"
    assert dossier["adresses"][0]["texte"].startswith("Bonjour Jeanne Martin,\n\nJe candidate.")
    assert "annuaire en ligne" in dossier["adresses"][0]["texte"]
    assert dossier["adresses"][0]["texte"].endswith("Signature")
    # Adresse saisie à la main : le message de Claude, signé, sans salutation nominative ni mention RGPD
    assert dossier["texte"] == "Madame, Monsieur,\n\nJe candidate.\n\nSignature"
    assert dossier["liens_linkedin"][0]["url"].startswith("https://www.linkedin.com/search/")


def test_candidature_email_invalide(client: TestClient) -> None:
    entreprise_id = ajouter_entreprise("Adresse invalide", 7.0)

    reponse = client.post(
        f"/api/entreprises/{entreprise_id}/candidature", json={"canal": "email", "destinataire": "pas-une-adresse"}
    )

    assert reponse.status_code == 422
    assert reponse.json()["detail"] == "Indique une adresse email valide."


def pdf(chemin: Path, contenu: bytes) -> Path:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(contenu)
    return chemin


def test_pieces_a_joindre(client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Des fichiers temporaires à la place de data/ : le test ne dépend pas de mes vrais documents
    monkeypatch.setattr("api.routes.entreprises.CHEMIN_CV", pdf(tmp_path / "cv.pdf", b"CV du profil"))
    monkeypatch.setattr("api.routes.entreprises.DOSSIER_CV", tmp_path / "cv_adaptes")
    monkeypatch.setattr("api.routes.entreprises.DOSSIER_LETTRES", tmp_path / "lettres")
    pdf(tmp_path / "cv_adaptes" / "cv-adapte.pdf", b"CV adapte")
    pdf(tmp_path / "lettres" / "lettre.pdf", b"Lettre")
    adaptee = ajouter_entreprise("Adaptee", 3.0, {})
    profil = ajouter_entreprise("Profil seul", 4.0, {})
    with closing(bd.connecter()) as c:
        # Chemins enregistrés avant un déplacement du projet : les fichiers sont retrouvés par leur nom
        bd.inserer(
            c,
            "cv_adaptes",
            {
                "offre_id": f"ent-{adaptee}",
                "chemin_pdf": "/ancien/projet/data/cv_adaptes/cv-adapte.pdf",
                "changements": [],
                "alertes": [],
                "date": bd.maintenant(),
            },
        )
        bd.inserer(
            c,
            "lettres_adaptees",
            {
                "offre_id": f"ent-{adaptee}",
                "chemin_pdf": "/ancien/projet/data/lettres/lettre.pdf",
                "objet": "Candidature",
                "paragraphes": [],
                "date": bd.maintenant(),
            },
        )

    dossiers = {d["nom"]: d for d in client.get("/api/a-envoyer").json()}
    cv = client.get(f"/api/entreprises/{adaptee}/cv")
    lettre = client.get(f"/api/entreprises/{adaptee}/lettre")

    assert (dossiers["Adaptee"]["cv"], dossiers["Adaptee"]["lettre"]) == ("adapte", True)
    assert (dossiers["Profil seul"]["cv"], dossiers["Profil seul"]["lettre"]) == ("profil", False)
    assert cv.content == b"CV adapte"
    assert cv.headers["content-type"] == "application/pdf"
    # Le nom du fichier que l'entreprise recevra
    assert cv.headers["content-disposition"].endswith('_CV_Adaptee.pdf"')
    assert lettre.content == b"Lettre"
    assert lettre.headers["content-disposition"].endswith('_LM_Adaptee.pdf"')
    # Pas de CV adapté : celui du profil ; pas de lettre : 404
    assert client.get(f"/api/entreprises/{profil}/cv").content == b"CV du profil"
    assert client.get(f"/api/entreprises/{profil}/lettre").status_code == 404


def test_sans_cv(client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("api.routes.entreprises.CHEMIN_CV", tmp_path / "absent.pdf")
    entreprise_id = ajouter_entreprise("Sans CV", 5.0, {})

    dossier = next(d for d in client.get("/api/a-envoyer").json() if d["nom"] == "Sans CV")
    reponse = client.get(f"/api/entreprises/{entreprise_id}/cv")

    assert dossier["cv"] is None
    assert reponse.status_code == 404
    assert reponse.json()["detail"] == "Aucun CV à joindre : importe ton CV dans Profil."


def test_lister_entreprises(client: TestClient) -> None:
    # À 90 km : loin des entreprises que test_preparation.py attend en tête de la sélection automatique
    nouvelle = ajouter_entreprise("Liste nouvelle", 90.2)
    prete = ajouter_entreprise("Liste prete", 90.3, {})
    envoyee = ajouter_entreprise("Liste envoyee", 90.4, {})
    ecartee = ajouter_entreprise("Liste ecartee", 90.5)
    en_file = ajouter_entreprise("Liste en file", 90.6)
    with closing(bd.connecter()) as c:
        c.execute("UPDATE entreprises SET taille = '50-99', ville = 'SAINT-MANDE' WHERE id = ?", (nouvelle,))
        c.commit()
        bd.ecarter_entreprises(c, [ecartee])
        bd.demander_preparations(c, [en_file])
    client.post(f"/api/entreprises/{envoyee}/candidature", json={"canal": "formulaire", "destinataire": "site"})

    entreprises = {e["id"]: e for e in client.get("/api/entreprises").json()}

    assert {
        i: (entreprises[i]["etat"], entreprises[i]["preparable"]) for i in (nouvelle, prete, envoyee, ecartee, en_file)
    } == {
        nouvelle: ("nouvelle", True),
        prete: ("prête", False),
        envoyee: ("envoyée", False),
        # Écartée sans email : on peut changer d'avis et la faire préparer
        ecartee: ("écartée", True),
        en_file: ("en file", False),
    }
    assert entreprises[nouvelle]["effectif_min"] == 50
    assert entreprises[nouvelle]["ville"] == "Saint-Mande"


def test_fiche(client: TestClient) -> None:
    nouvelle = ajouter_entreprise("Fiche nouvelle", 91.0)
    envoyee = ajouter_entreprise("Fiche envoyee", 91.5, {"site_web": "https://envoyee.fr"})
    client.post(f"/api/entreprises/{envoyee}/candidature", json={"canal": "formulaire", "destinataire": "site"})

    sans_email = client.get(f"/api/entreprises/{nouvelle}").json()
    complete = client.get(f"/api/entreprises/{envoyee}").json()

    assert sans_email["entreprise"]["etat"] == "nouvelle"
    assert sans_email["dossier"] is None
    assert sans_email["candidatures"] == []
    assert (sans_email["versions_email"], sans_email["lettre_redigee"], sans_email["cv_adapte"]) == (0, None, None)
    assert complete["entreprise"]["etat"] == "envoyée"
    assert complete["dossier"]["site_web"] == "https://envoyee.fr"
    assert complete["versions_email"] == 1
    assert [(x["canal"], x["destinataire"]) for x in complete["candidatures"]] == [("formulaire", "site")]
    assert client.get("/api/entreprises/inconnue").status_code == 404


def test_fiche_echec(client: TestClient) -> None:
    entreprise_id = ajouter_entreprise("Fiche echec", 92.0)
    with closing(bd.connecter()) as c:
        bd.demander_preparations(c, [entreprise_id])
        bd.changer_preparation(c, entreprise_id, "échec", "Claude : réponse invalide")

    fiche = client.get(f"/api/entreprises/{entreprise_id}").json()

    assert fiche["entreprise"]["etat"] == "échec"
    assert fiche["erreur_preparation"] == "Claude : réponse invalide"


def test_retablir(client: TestClient) -> None:
    entreprise_id = ajouter_entreprise("Retablie", 93.0)
    client.post("/api/entreprises/ecartees", json={"entreprise_ids": [entreprise_id]})

    reponse = client.delete(f"/api/entreprises/ecartees/{entreprise_id}")

    assert reponse.status_code == 204
    assert client.get(f"/api/entreprises/{entreprise_id}").json()["entreprise"]["etat"] == "nouvelle"
    # Plus écartée : la remettre une seconde fois n'a pas de sens
    assert client.delete(f"/api/entreprises/ecartees/{entreprise_id}").status_code == 404
