"""API locale d'Alternance Copilot, consommée par l'interface React.

Lancement depuis la racine du projet :
    uv run python -m uvicorn api.main:app --reload --reload-dir api --reload-dir src

Uvicorn n'écoute que sur 127.0.0.1 par défaut. En développement, Vite (frontend/) transmet à l'API toutes les
requêtes qui commencent par /api : navigateur et API partagent la même origine, aucune règle CORS n'est nécessaire.
Documentation interactive : http://127.0.0.1:8000/api/docs
"""

from dotenv import load_dotenv
from fastapi import FastAPI

from api.routes import (
    automatisation,
    candidatures,
    destinataires,
    entreprises,
    navigation,
    offres,
    preparations,
    profil,
    redaction,
)
from api.schemas import Sante
from src.config import CHEMIN_ENV

load_dotenv(CHEMIN_ENV)  # chemin explicite : indépendant du dossier courant

app = FastAPI(
    title="Alternance Copilot",
    version="0.1.0",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)
app.include_router(navigation.router, prefix="/api")
app.include_router(offres.router, prefix="/api")
app.include_router(candidatures.router, prefix="/api")
app.include_router(entreprises.router, prefix="/api")
app.include_router(preparations.router, prefix="/api")
app.include_router(redaction.router, prefix="/api")
app.include_router(destinataires.router, prefix="/api")
app.include_router(profil.router, prefix="/api")
app.include_router(automatisation.router, prefix="/api")


@app.get("/api/sante", tags=["système"])
def sante() -> Sante:
    """Répond tant que le serveur tourne : sert à vérifier que le frontend joint bien l'API."""
    return Sante()
