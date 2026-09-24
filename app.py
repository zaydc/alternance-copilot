"""Interface web locale d'Alternance Copilot.

Lancement : double-cliquer sur « Alternance Copilot.bat », ou depuis la racine du projet :
    .venv\\Scripts\\python.exe -m streamlit run app.py

Les pages sont dans interface/ ; ce fichier ne fait que les assembler et lancer ce qui doit tourner à l'ouverture.
"""

from datetime import datetime, timedelta, timezone

import streamlit as st
from dotenv import load_dotenv

from interface import candidatures, commun, cv, entretien, offres, profil, suivi
from src import automatisation, preparation, stockage

load_dotenv()
st.set_page_config(page_title="Alternance Copilot", page_icon=":material/rocket_launch:", layout="wide")

RATTRAPAGE_COLLECTE_HEURES = 12


def au_demarrage() -> None:
    """Une fois par ouverture : si la tâche du matin n'a pas tourné (PC éteint), collecte sans notation (aucun token) ;
    puis Claude complète en arrière-plan le stock de candidatures prêtes, s'il en manque."""
    if st.session_state.get("demarrage_fait"):
        return
    st.session_state.demarrage_fait = True
    with commun.connexion() as c:
        derniere = stockage.derniere_collecte(c)
    if derniere is None or datetime.now(timezone.utc) - datetime.fromisoformat(derniere) > timedelta(hours=RATTRAPAGE_COLLECTE_HEURES):
        with st.spinner("Collecte des nouvelles offres…"):
            automatisation.executer(origine="application", avec_notation=False, avec_preparation=False)
    commun.completer_stock()


st.html(commun.STYLE)
au_demarrage()
with commun.connexion() as c:
    pretes = sum(preparation.a_envoyer(e) for e in stockage.lister_entreprises(c))
    relances = len(stockage.candidatures_a_relancer(c))

# Les compteurs dans les titres : ce qui attend, visible depuis n'importe quelle page
st.navigation([
    st.Page(candidatures.page_a_envoyer, title=f"À envoyer · {pretes}" if pretes else "À envoyer",
            icon=":material/send:", url_path="a-envoyer", default=True),
    st.Page(candidatures.page_entreprises, title="Entreprises", icon=":material/apartment:", url_path="entreprises"),
    st.Page(offres.page, title="Offres", icon=":material/work:", url_path="offres"),
    st.Page(suivi.page, title=f"Suivi · {relances}" if relances else "Suivi", icon=":material/checklist:",
            url_path="suivi"),
    st.Page(entretien.page, title="Entretien", icon=":material/record_voice_over:", url_path="entretien"),
    st.Page(cv.page, title="CV et lettre", icon=":material/description:", url_path="cv"),
    st.Page(profil.page, title="Profil", icon=":material/person:", url_path="profil"),
], position="top").run()
