"""Suivi des candidatures et relances (J+7 après l'envoi, deux au plus)."""

import streamlit as st

from interface.candidatures import ADRESSE_EMAIL, nom_contact, personnaliser_salutation
from interface.commun import connexion, date_lisible, entete, pluriel
from src import candidature, envoi, hunter, relance, stockage
from src.llm_client import ErreurLLM

STATUTS = ["envoyée", "relancée", "entretien", "refus", "sans suite"]


def changer_statut(candidature_id: int, statut: str, message: str | None = None) -> None:
    with connexion() as c:
        stockage.changer_statut(c, candidature_id, statut)
    if message:
        st.toast(message)


def rediger(cand) -> None:
    with st.spinner("Claude rédige la relance…"):
        try:
            with connexion() as c:
                relance.rediger_relance(c, cand)
            st.rerun()
        except ErreurLLM as erreur:
            st.error(str(erreur))


def carte_relance(cand) -> None:
    with st.container(border=True):
        st.markdown(f"**{cand['nom']}** · {cand['canal']} : {cand['destinataire']}")
        st.caption(f"Envoyée le {date_lisible(cand['date_envoi'])} · sans réponse depuis {cand['jours_sans_reponse']} "
                   f"jours · relance {cand['nb_relances'] + 1} sur {stockage.MAX_RELANCES}")
        with connexion() as c:
            brouillon = stockage.relance_en_attente(c, cand["id"])
        par_outlook = (envoi.configure() and cand["canal"] == "email"
                       and ADRESSE_EMAIL.fullmatch(cand["destinataire"] or "") is not None)
        texte = None
        if brouillon:
            nom = nom_contact(hunter.resultats_connus(cand["entreprise_id"]), cand["destinataire"]) if cand["entreprise_id"] else None
            texte = st.text_area("Relance (modifiable)", f"{personnaliser_salutation(brouillon['corps'], nom)}\n\n"
                                 f"{candidature.lire_signature()}", height=220, key=f"relance-{brouillon['id']}")
            if not par_outlook:
                with st.expander("Copier la relance"):
                    st.code(f"Objet : {brouillon['objet']}\n\n{texte}", language=None, wrap_lines=True)
        elif cand["canal"] != "email":
            st.caption(f"Candidature par {cand['canal']} : relance possible si tu as trouvé un contact, sinon clos-la.")

        with st.container(horizontal=True, vertical_alignment="center"):
            if brouillon is None:
                if st.button("Rédiger la relance", key=f"rediger-{cand['id']}", icon=":material/auto_awesome:",
                             type="primary" if cand["canal"] == "email" else "secondary"):
                    rediger(cand)
            else:
                # Réponse au message déjà envoyé : même fil chez le recruteur, candidature citée en dessous
                if par_outlook and st.button("Envoyer par Outlook", key=f"outlook-{brouillon['id']}", type="primary",
                                             icon=":material/send:"):
                    with st.spinner(f"Envoi à {cand['destinataire']} par Outlook…"):
                        try:
                            envoi.envoyer(cand["destinataire"], brouillon["objet"], texte, relance=True)
                        except envoi.ErreurEnvoi as erreur:
                            st.error(str(erreur))
                        else:
                            with connexion() as c:
                                stockage.marquer_relance_envoyee(c, brouillon["id"], cand["id"])
                            st.toast(f"Relance envoyée à {cand['destinataire']}")
                            st.rerun()
                if st.button("Déjà envoyée à la main" if par_outlook else "Relance envoyée", key=f"envoyee-{brouillon['id']}",
                             type="secondary" if par_outlook else "primary"):
                    with connexion() as c:
                        stockage.marquer_relance_envoyee(c, brouillon["id"], cand["id"])
                    st.rerun()
                if st.button("Réécrire", key=f"reecrire-{brouillon['id']}", type="tertiary", icon=":material/refresh:"):
                    rediger(cand)
            st.space("stretch")
            st.button("Ils ont répondu", key=f"repondu-{cand['id']}", type="tertiary", icon=":material/mark_email_read:",
                      on_click=changer_statut, args=(cand["id"], "entretien", f"{cand['nom']} : réponse reçue"),
                      help="Passe la candidature en « entretien » : plus de relance")
            st.button("Refusé", key=f"refuse-{cand['id']}", type="tertiary", icon=":material/close:",
                      on_click=changer_statut, args=(cand["id"], "refus", f"{cand['nom']} : refus noté"),
                      help="Plus de relance")
            st.button("Clore", key=f"clore-{cand['id']}", type="tertiary", icon=":material/archive:",
                      on_click=changer_statut, args=(cand["id"], "sans suite", f"{cand['nom']} : close sans suite"),
                      help="Ne plus relancer (statut « sans suite »)")


def rediger_toutes(a_rediger: list) -> None:
    with st.status(f"Rédaction de {pluriel(len(a_rediger), 'relance')}…", expanded=True) as statut:
        try:
            with connexion() as c:
                for cand in a_rediger:
                    st.write(cand["nom"])
                    relance.rediger_relance(c, cand)
            statut.update(label="Relances rédigées", state="complete")
            st.rerun()
        except ErreurLLM as erreur:
            statut.update(label="Rédaction interrompue", state="error")
            st.error(str(erreur))


def marquer_refus(en_cours: list) -> None:
    """Refus reçus, même pour une candidature pas encore à relancer : plus aucune relance ne sera proposée."""
    with st.popover("Marquer des refus", icon=":material/close:", disabled=not en_cours):
        par_id = {c["id"]: c for c in en_cours}
        choix = st.multiselect("Candidatures refusées", list(par_id), key="refus-choix", placeholder="Choisis une ou plusieurs",
                               format_func=lambda i: f"{par_id[i]['nom']} · {date_lisible(par_id[i]['date_envoi'])[:10]}")
        if st.button("Refusé", key="refus-valider", type="primary", disabled=not choix):
            with connexion() as c:
                for candidature_id in choix:
                    stockage.changer_statut(c, candidature_id, "refus")
            st.toast(f"{pluriel(len(choix), 'refus', 'refus')} noté(s)")
            st.rerun()


def page() -> None:
    entete("Suivi", f"Chaque candidature envoyée, et sa relance proposée {stockage.DELAI_RELANCE_JOURS} jours après, "
                    f"{stockage.MAX_RELANCES} fois au plus. Les relances par email sont rédigées d'avance chaque matin.")
    with connexion() as c:
        toutes = stockage.candidatures(c)
        a_relancer = stockage.candidatures_a_relancer(c)
        sans_brouillon = [x for x in a_relancer if stockage.relance_en_attente(c, x["id"]) is None]

    if not toutes:
        st.info("Aucune candidature pour l'instant : elles arrivent ici dès que tu en envoies une (page **À envoyer**) "
                "ou que tu marques une offre comme postulée.")
        return

    colonnes = st.columns(5)
    colonnes[0].metric("Candidatures", len(toutes), border=True)
    colonnes[1].metric("En attente de réponse", sum(x["statut"] in stockage.STATUTS_EN_COURS for x in toutes), border=True)
    colonnes[2].metric("Entretiens", sum(x["statut"] == "entretien" for x in toutes), border=True)
    colonnes[3].metric("Refus", sum(x["statut"] == "refus" for x in toutes), border=True)
    colonnes[4].metric("À relancer", len(a_relancer), border=True)

    with st.container(horizontal=True, vertical_alignment="center"):
        st.subheader(f"À relancer ({len(a_relancer)})", anchor=False, width="content")
        st.space("stretch")
        rediger_tout = bool(sans_brouillon) and st.button(
            f"Rédiger {pluriel(len(sans_brouillon), 'relance')}", icon=":material/auto_awesome:", key="rediger-toutes",
            help="Claude, effort bas, sans recherche web")
        marquer_refus([x for x in toutes if x["statut"] in stockage.STATUTS_EN_COURS])
    if rediger_tout:
        rediger_toutes(sans_brouillon)
    if a_relancer:
        for cand in a_relancer:
            carte_relance(cand)
    else:
        st.success("Rien à relancer aujourd'hui.", icon=":material/check_circle:")

    st.subheader("Toutes les candidatures", anchor=False)
    tableau = [{"Candidature": x["nom"], "Canal": x["canal"], "Destinataire": x["destinataire"],
                "Envoyée le": date_lisible(x["date_envoi"]), "Relances": x["nb_relances"], "Statut": x["statut"]}
               for x in toutes]
    st.data_editor(
        tableau, key="suivi", hide_index=True, width="stretch", row_height=36,
        disabled=["Candidature", "Canal", "Destinataire", "Envoyée le", "Relances"],
        column_config={"Statut": st.column_config.SelectboxColumn("Statut", options=STATUTS, required=True),
                       "Candidature": st.column_config.TextColumn(width="large")},
    )
    # Changements de statut faits dans le tableau : { index de ligne : { colonne : nouvelle valeur } }
    modifications = st.session_state.get("suivi", {}).get("edited_rows", {})
    with connexion() as c:
        for index, changement in modifications.items():
            if "Statut" in changement and toutes[int(index)]["statut"] != changement["Statut"]:
                stockage.changer_statut(c, toutes[int(index)]["id"], changement["Statut"])
