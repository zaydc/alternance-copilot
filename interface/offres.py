"""Offres d'alternance collectées, notées sur 100 par rapport au profil."""

import json
from datetime import UTC, datetime

import streamlit as st

from interface.commun import aller_a, connexion, date_lisible, entete, pluriel, profil_requis
from src import bd
from src.candidat.profil import profil_en_cache
from src.ia.llm_client import ErreurLLM
from src.offres import notation

PERIODES = {"3 jours": 3, "1 semaine": 7, "2 semaines": bd.AGE_MAX_JOURS}
CRITERES = [("Technique", "score_technique"), ("Niveau", "score_niveau"), ("Distance", "score_distance"),
            ("Rythme", "score_rythme")]


def couleur_score(score: int) -> str:
    return "green" if score >= 60 else "orange" if score >= 40 else "red"


def anciennete(iso: str) -> str:
    jours = (datetime.now(UTC) - datetime.fromisoformat(iso.replace("Z", "+00:00"))).days
    return "publiée aujourd'hui" if jours == 0 else "publiée hier" if jours == 1 else f"publiée il y a {jours} jours"


def noter() -> None:
    with st.status("Notation par Claude…", expanded=True) as statut:
        try:
            total = notation.noter_offres(progression=st.write)
            statut.update(label=f"{pluriel(total, 'offre notée', 'offres notées')}", state="complete")
            st.rerun()
        except ErreurLLM as erreur:
            statut.update(label="Échec de la notation", state="error")
            st.error(str(erreur))


def carte_offre(ligne, candidature) -> None:
    with st.container(border=True):
        score, corps = st.columns([1, 11])
        score.markdown(f"## :{couleur_score(ligne['score'])}[{ligne['score']}]")
        with corps:
            st.markdown(f"**{ligne['titre']}**")
            st.caption(f"{ligne['entreprise'] or 'Entreprise non communiquée'} · {ligne['adresse']} · "
                       f"{ligne['distance_km']} km · {anciennete(ligne['date_publication'])} · via {ligne['source']}")
            st.write(ligne["justification"])
            st.caption(" · ".join(f"{nom} {ligne[cle]}" for nom, cle in CRITERES))
            with st.expander("Points forts et points de vigilance"):
                forts, vigilance = st.columns(2)
                forts.markdown("**Points forts**" + "".join(f"\n- {p}" for p in json.loads(ligne["points_forts"])))
                vigilance.markdown("**Vigilance**" + "".join(f"\n- {p}" for p in json.loads(ligne["points_vigilance"])))
            with st.container(horizontal=True, vertical_alignment="center"):
                st.link_button("Voir l'offre et postuler", ligne["url_candidature"], icon=":material/open_in_new:")
                if st.button("Adapter mon CV", key=f"cv-{ligne['offre_id']}", icon=":material/description:"):
                    st.session_state.cv_cible = ligne["offre_id"]
                    aller_a("cv")
                if candidature:
                    st.badge(f"Postulé le {date_lisible(candidature['date_envoi'])[:10]} · {candidature['statut']}",
                             color="green", icon=":material/check:")
                elif st.button("J'ai postulé", key=f"postule-{ligne['offre_id']}", type="tertiary",
                               icon=":material/check:"):
                    with connexion() as c:
                        bd.enregistrer_candidature(c, {
                            "offre_id": ligne["offre_id"], "nom": f"{ligne['titre']} ({ligne['entreprise'] or 'offre'})",
                            "destinataire": "plateforme de l'offre", "canal": "offre"})
                    st.toast(f"Candidature enregistrée : relance proposée dans {bd.DELAI_RELANCE_JOURS} jours")
                    st.rerun()


def page() -> None:
    entete("Offres", "Offres d'alternance collectées chaque matin (La bonne alternance, France Travail, Welcome to the "
                     "Jungle, Apec, JobTeaser, emploi public), notées sur 100 par Claude selon ton profil. "
                     "Écoles et CFA masqués.")
    if not profil_requis():
        return
    _, hash_cv = profil_en_cache()

    filtres = st.columns([3, 3, 2], vertical_alignment="bottom")
    periode = filtres[0].segmented_control("Publiées depuis", list(PERIODES), default="2 semaines", required=True)
    score_min = filtres[1].slider("Score minimum", 0, 100, 0, step=5)
    masquer = filtres[2].toggle("Masquer celles où j'ai postulé", value=True)

    with connexion() as c:
        total = bd.nombre_offres_actives(c, PERIODES[periode])
        lignes = bd.classement(c, hash_cv, PERIODES[periode])
        exclues = bd.offres_exclues(c, PERIODES[periode])
        postulees = {x["offre_id"]: x for x in reversed(bd.candidatures(c)) if x["offre_id"]}

    a_noter = total - len(lignes)
    with st.container(horizontal=True, vertical_alignment="center"):
        st.markdown(f"**{total}** offres publiées depuis {periode} · **{len(lignes)}** notées")
        if a_noter > 0:
            st.space("stretch")
            if st.button(f"Noter {pluriel(a_noter, 'nouvelle offre', 'nouvelles offres')}", type="primary",
                         icon=":material/auto_awesome:",
                         help="Utilise le quota Claude (≈ 1 min 30 par lot de 10). Sinon, la tâche du matin note "
                              "le lundi, le mercredi et le vendredi."):
                noter()

    visibles = [ligne for ligne in lignes
                if ligne["score"] >= score_min and not (masquer and ligne["offre_id"] in postulees)]
    if not lignes:
        st.info(f"Aucune offre publiée depuis {periode} : élargis la période." if not total
                else "Aucune offre notée pour l'instant.")
    elif not visibles:
        st.info("Aucune offre avec ces filtres.")
    for ligne in visibles:
        carte_offre(ligne, postulees.get(ligne["offre_id"]))

    if exclues:
        with st.expander(f"{pluriel(len(exclues), 'offre')} d'écoles ou de CFA masquée(s)", icon=":material/school:"):
            for offre in exclues:
                st.markdown(f"- [{offre['titre']}]({offre['url_candidature']}) · {offre['entreprise'] or '?'} · "
                            f"*{offre['exclusion']}*")
