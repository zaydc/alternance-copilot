"""Modèles des réponses de l'API.

Ils décrivent le contrat entre le serveur et l'interface : FastAPI les publie dans le schéma OpenAPI, d'où
`npm run api:types` génère les types TypeScript du frontend (frontend/src/api/schema.d.ts).
"""

from typing import Literal

from pydantic import BaseModel, Field


class Sante(BaseModel):
    statut: Literal["ok"] = "ok"


class Compteurs(BaseModel):
    """Ce qui attend l'utilisateur, affiché dans la navigation quelle que soit la page."""

    a_envoyer: int = Field(description="Candidatures préparées par Claude, prêtes à partir")
    a_relancer: int = Field(description="Candidatures sans réponse dont la relance est due")


class Offre(BaseModel):
    """Une offre de la liste, avec sa note."""

    id: str
    titre: str
    entreprise: str | None
    score: int | None = Field(description="Note sur 100 ; null si l'offre n'est pas encore notée")
