"""Éléments partagés par les pages : accès à la base, formats d'affichage, navigation et style."""

from contextlib import closing
from datetime import UTC, datetime

import streamlit as st

from src import bd
from src.candidat.profil import profil_en_cache
from src.candidatures import preparation

TAILLES = {
    "0-0": "0 salarié", "1-2": "1 à 2", "3-5": "3 à 5", "6-9": "6 à 9", "10-19": "10 à 19",
    "20-49": "20 à 49", "50-99": "50 à 99", "100-199": "100 à 199", "200-249": "200 à 249",
    "250-499": "250 à 499", "500-999": "500 à 999", "1000-1999": "1 000 à 1 999",
    "2000-4999": "2 000 à 4 999", "5000-9999": "5 000 à 9 999", "10000+": "10 000 et plus",
}

# Retouches que le thème (.streamlit/config.toml) ne permet pas : marges du haut et largeur de lecture
STYLE = """
<style>
[data-testid="stMainBlockContainer"] { padding-top: 3.5rem; padding-bottom: 4rem; max-width: 1240px; }
[data-testid="stCaptionContainer"] p { line-height: 1.5; }
</style>
"""


def connexion():
    return closing(bd.connecter())


def date_lisible(iso: str | None) -> str:
    return datetime.fromisoformat(iso).astimezone().strftime("%d/%m/%Y à %H:%M") if iso else "jamais"


def aujourd_hui(iso: str) -> bool:
    return datetime.fromisoformat(iso).astimezone().date() == datetime.now(UTC).astimezone().date()


def libelle_effectif(taille: str | None) -> str:
    if not taille:
        return "effectif inconnu"
    libelle = TAILLES.get(taille, taille)
    return libelle if "salarié" in libelle else f"{libelle} salariés"


def pluriel(nombre: int, mot: str, pluriel_de: str | None = None) -> str:
    """pluriel(3, "relance") → « 3 relances »."""
    return f"{nombre} {mot if nombre < 2 else pluriel_de or mot + 's'}"


def entete(titre: str, description: str | None = None) -> None:
    st.title(titre)
    if description:
        st.caption(description)


def aller_a(url_path: str) -> None:
    """Change de page. Streamlit reconnaît une page à son url_path : pas besoin de l'objet créé dans app.py."""
    st.switch_page(st.Page(lambda: None, title=url_path, url_path=url_path))


def profil_requis() -> bool:
    """Vrai si le profil est extrait ; sinon, invite à importer le CV et renvoie faux."""
    if profil_en_cache():
        return True
    with st.container(border=True):
        st.markdown("**Commence par importer ton CV** : Claude en extrait ton profil, qui sert à tout le reste.")
        if st.button("Importer mon CV", type="primary", icon=":material/upload_file:"):
            aller_a("profil")
    return False


def completer_stock() -> list[str]:
    """Met Claude au travail en arrière-plan s'il manque des candidatures prêtes (voir preparation.STOCK_CIBLE)."""
    if not profil_en_cache():
        return []
    with connexion() as c:
        entreprise_ids = preparation.completer_stock(c)
    if entreprise_ids:
        preparation.lancer_en_arriere_plan()
    return entreprise_ids
