"""Tests des contacts d'une entreprise. Aucun appel réseau : Hunter, Prospeo et le registre national sont simulés,
et aucun test ne consomme de crédit."""

from contextlib import closing

import httpx
import pytest
from fastapi.testclient import TestClient

from src import bd
from src.destinataires import hunter, prospeo

# Même date que dans test_entreprises.py : lister_entreprises ne garde que les entreprises de la dernière collecte
COLLECTE = "2030-01-01T00:00:00+00:00"
DIRIGEANTE = {"nom": "Martin", "prenoms": "Jeanne Marie", "qualite": "Présidente"}
# Une société au registre : pas de prénom, pas d'adresse à chercher
HOLDING = {"nom": "Martin Holding", "prenoms": "", "qualite": "Président de SAS"}


class FauxHunter:
    """Remplace l'appel à l'API Hunter (hunter._appel) : le code de cache de hunter.py est testé pour de vrai, et
    chaque appel est noté, pour vérifier qu'une recherche déjà faite ne coûte pas un second crédit."""

    def __init__(self) -> None:
        self.recherches = 10
        self.verifications = 10
        self.appels: list[str] = []

    def __call__(self, chemin: str, parametres: dict) -> dict:
        self.appels.append(chemin)
        if chemin == "account":
            return {
                "requests": {
                    "searches": {"remaining": self.recherches},
                    "verifications": {"remaining": self.verifications},
                }
            }
        if chemin == "email-finder":
            prenom, nom = parametres["first_name"], parametres["last_name"]
            return {
                "email": f"{prenom.lower()}.{nom.lower()}@{parametres['domain']}",
                "score": 90,
                "first_name": prenom,
                "last_name": nom,
                "position": "CTO",
                "verification": {"status": "valid"},
            }
        if chemin == "domain-search":
            return {"pattern": "{first}.{last}", "emails": [{"value": f"rh@{parametres['domain']}", "confidence": 80}]}
        if chemin == "email-verifier":
            return {"status": "valid", "score": 95}
        raise AssertionError(f"Appel Hunter inattendu : {chemin}")


@pytest.fixture(autouse=True)
def faux_hunter(monkeypatch: pytest.MonkeyPatch) -> FauxHunter:
    """Pour chaque test du fichier : Hunter simulé, Prospeo non configuré, une dirigeante au registre national."""
    faux = FauxHunter()
    monkeypatch.setattr("src.destinataires.hunter._appel", faux)

    def prospeo_absent() -> dict:
        raise prospeo.ErreurProspeo("Aucune clé Prospeo : ajoute PROSPEO_API_KEY dans .env")

    monkeypatch.setattr("src.destinataires.prospeo.quota", prospeo_absent)
    monkeypatch.setattr("src.destinataires.contacts.dirigeants", lambda siret: [DIRIGEANTE, HOLDING])
    return faux


def ajouter_entreprise(nom: str, distance_km: float) -> str:
    """Une entreprise préparée par Claude : son site et une adresse publiée. À 99 km et plus : loin des entreprises
    que la sélection automatique de test_preparation.py doit choisir."""
    entreprise_id = f"contact-{nom.lower().replace(' ', '-')}"
    publiee = {"adresse": "contact@exemple.fr", "usage": "contact", "verifiee": True, "source": "https://exemple.fr"}
    with closing(bd.connecter()) as c:
        bd.enregistrer(
            c,
            "entreprises",
            [{"id": entreprise_id, "nom": nom, "distance_km": distance_km, "siret": "12345678900011"}],
            COLLECTE,
        )
        email = {"objet": "Candidature", "corps": "Madame, Monsieur,", "personnalise": 1}
        bd.enregistrer_email(
            c,
            {
                "entreprise_id": entreprise_id,
                "date": bd.maintenant(),
                "site_web": "https://www.exemple.fr",
                "emails_publics": [publiee],
                **email,
            },
        )
    return entreprise_id


def chercher(client: TestClient, entreprise_id: str, quoi: str, prenom: str = "Jeanne") -> httpx.Response:
    personne = {"domaine": "exemple.fr", "prenom": prenom, "nom": "Martin"}
    return client.post(f"/api/entreprises/{entreprise_id}/contacts/{quoi}", json=personne)


def test_contacts(client: TestClient) -> None:
    entreprise_id = ajouter_entreprise("Contacts", 99.0)
    # Une recommandation pour une adresse qui n'est plus dans la liste : elle n'est pas montrée
    with closing(bd.connecter()) as c:
        bd.enregistrer_recommandation(c, entreprise_id, "ancien@exemple.fr", "Ancienne recommandation.")

    contacts = client.get(f"/api/entreprises/{entreprise_id}/contacts").json()

    # Le premier prénom seulement : c'est celui que Hunter et Prospeo attendent. La société n'est pas gardée
    assert contacts["dirigeants"] == [{"prenom": "Jeanne", "nom": "Martin", "qualite": "Présidente"}]
    assert not any("Holding" in lien["libelle"] for lien in contacts["liens_linkedin"])
    assert contacts["registre_injoignable"] is False
    assert [p["adresse"] for p in contacts["publiees"]] == ["contact@exemple.fr"]
    assert contacts["trouvees"] == []
    assert contacts["recommandation"] is None
    # Le domaine vient du site, sans « www. »
    assert contacts["domaine"] == "exemple.fr"
    assert contacts["format"] is None
    assert contacts["annuaire"] == "https://annuaire-entreprises.data.gouv.fr/etablissement/12345678900011"
    # Une recherche LinkedIn par dirigeant, en plus des recherches générales
    assert any("Jeanne Martin" in lien["libelle"] for lien in contacts["liens_linkedin"])
    assert client.get("/api/entreprises/inconnue/contacts").status_code == 404


def test_registre_injoignable(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    entreprise_id = ajouter_entreprise("Registre", 99.1)

    def injoignable(siret: str) -> list[dict]:
        raise httpx.ConnectError("Pas de réseau")

    monkeypatch.setattr("src.destinataires.contacts.dirigeants", injoignable)

    contacts = client.get(f"/api/entreprises/{entreprise_id}/contacts").json()

    # La fiche reste utilisable : seuls les dirigeants manquent
    assert (contacts["dirigeants"], contacts["registre_injoignable"]) == ([], True)
    assert contacts["domaine"] == "exemple.fr"


def test_quotas(client: TestClient) -> None:
    assert client.get("/api/quotas").json() == {"hunter": {"recherches": 10, "verifications": 10}, "prospeo": None}


def test_chercher_personne(client: TestClient, faux_hunter: FauxHunter) -> None:
    entreprise_id = ajouter_entreprise("Personne", 99.2)

    reponse = chercher(client, entreprise_id, "personne")

    assert reponse.status_code == 200
    assert reponse.json() == {"adresse": "jeanne.martin@exemple.fr", "fournisseur": "Hunter", "statut": None}
    trouvees = client.get(f"/api/entreprises/{entreprise_id}/contacts").json()["trouvees"]
    assert [(t["email"], t["poste"], t["statut"]) for t in trouvees] == [
        ("jeanne.martin@exemple.fr", "Jeanne Martin · CTO", "valid")
    ]
    # La même recherche une seconde fois : relue en base, aucun nouvel appel payant
    chercher(client, entreprise_id, "personne")
    assert faux_hunter.appels.count("email-finder") == 1


def test_relais_prospeo(client: TestClient, monkeypatch: pytest.MonkeyPatch, faux_hunter: FauxHunter) -> None:
    entreprise_id = ajouter_entreprise("Relais", 99.3)
    faux_hunter.recherches = 0
    monkeypatch.setattr("src.destinataires.prospeo.quota", lambda: {"credits": 5})
    monkeypatch.setattr("src.destinataires.prospeo.trouver_email", lambda *args: None)

    reponse = chercher(client, entreprise_id, "personne")

    # Plus de recherches Hunter ce mois-ci : Prospeo prend le relais (rien trouvé, aucun crédit consommé)
    assert reponse.json() == {"adresse": None, "fournisseur": "Prospeo", "statut": None}
    assert "email-finder" not in faux_hunter.appels

    # Plus de crédit nulle part
    monkeypatch.setattr("src.destinataires.prospeo.quota", lambda: {"credits": 0})
    assert chercher(client, entreprise_id, "personne").status_code == 409


def test_domaine_puis_deduction(client: TestClient, faux_hunter: FauxHunter) -> None:
    entreprise_id = ajouter_entreprise("Domaine", 99.4)
    url = f"/api/entreprises/{entreprise_id}/contacts"

    # Sans format connu, rien à déduire
    assert chercher(client, entreprise_id, "deduction").status_code == 409

    reponse = client.post(f"{url}/domaine", json={"domaine": "exemple.fr"})

    assert reponse.json() == {"format": "prenom.nom", "adresses": 1}
    assert client.get(url).json()["format"] == "prenom.nom"

    # Le format appliqué à un nom, accents retirés, puis vérifié : une vérification, pas de recherche
    deduite = chercher(client, entreprise_id, "deduction", prenom="Élodie").json()
    assert deduite == {"adresse": "elodie.martin@exemple.fr", "fournisseur": "Hunter", "statut": "valid"}
    assert faux_hunter.appels.count("email-verifier") == 1
    assert "elodie.martin@exemple.fr" in [t["email"] for t in client.get(url).json()["trouvees"]]

    # Un domaine mal formé est refusé avant tout appel
    assert client.post(f"{url}/domaine", json={"domaine": "pas un domaine"}).status_code == 422


def test_hunter_sans_credit_ou_en_erreur(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, faux_hunter: FauxHunter
) -> None:
    entreprise_id = ajouter_entreprise("Erreur", 99.5)
    faux_hunter.recherches = 0

    sans_credit = client.post(f"/api/entreprises/{entreprise_id}/contacts/domaine", json={"domaine": "exemple.fr"})

    assert sans_credit.status_code == 409
    assert sans_credit.json()["detail"] == "Plus de recherches Hunter ce mois-ci."

    faux_hunter.recherches = 10

    def en_erreur(chemin: str, parametres: dict) -> dict:
        if chemin == "account":
            return faux_hunter(chemin, parametres)
        raise hunter.ErreurHunter("Hunter (500) : erreur interne")

    monkeypatch.setattr("src.destinataires.hunter._appel", en_erreur)

    reponse = chercher(client, entreprise_id, "personne")

    assert reponse.status_code == 502
    assert reponse.json()["detail"] == "Hunter (500) : erreur interne"


def test_recommandation(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    entreprise_id = ajouter_entreprise("Recommandation", 99.6)
    url = f"/api/entreprises/{entreprise_id}/contacts"
    monkeypatch.setattr("api.routes.destinataires.profil_en_cache", lambda: True)
    choix = hunter.RecommandationContact(email="paul.martin@exemple.fr", raison="Il dirige l'équipe technique.")
    monkeypatch.setattr("src.destinataires.hunter.recommander_contact", lambda trouvees, entreprise_id: choix)

    # Une seule adresse trouvée : rien à comparer
    chercher(client, entreprise_id, "personne")
    assert client.post(f"{url}/recommandation").status_code == 409

    chercher(client, entreprise_id, "personne", prenom="Paul")
    reponse = client.post(f"{url}/recommandation")

    assert reponse.status_code == 200
    assert reponse.json() == {"email": "paul.martin@exemple.fr", "raison": "Il dirige l'équipe technique."}
    assert client.get(url).json()["recommandation"]["email"] == "paul.martin@exemple.fr"
