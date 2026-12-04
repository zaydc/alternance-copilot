"""Profil (CV importé et compléments), modèle du CV adapté, signature des emails, et automatisation."""

import streamlit as st

from interface.commun import connexion, date_lisible, entete
from interface.offres import noter
from src import automatisation, bd
from src.candidat import profil as profil_module
from src.candidat.profil import CHEMIN_CV, charger_profil, profil_en_cache
from src.candidatures import candidature, preparation
from src.documents import cv_modele
from src.ia.llm_client import ErreurLLM
from src.offres import collecte


@st.cache_data(ttl=300, show_spinner=False)
def tache_active() -> bool:
    return automatisation.tache_planifiee_active()


def extraire() -> None:
    with st.spinner("Claude lit ton CV…"):
        try:
            charger_profil()
            st.toast("Profil extrait : les offres seront renotées pour ce CV.")
            st.rerun()
        except ErreurLLM as erreur:
            st.error(str(erreur))


def onglet_profil() -> None:
    fichier = st.file_uploader("CV (PDF)", type="pdf", help="Stocké uniquement sur ton ordinateur, dans data/")
    if fichier is not None and st.button("Importer ce CV et extraire le profil", type="primary", icon=":material/upload_file:"):
        CHEMIN_CV.parent.mkdir(parents=True, exist_ok=True)
        CHEMIN_CV.write_bytes(fichier.getvalue())
        extraire()

    en_cache = profil_en_cache()
    if not en_cache:
        if CHEMIN_CV.exists():
            st.warning("Le CV a changé depuis la dernière extraction.")
            if st.button("Extraire le profil du CV actuel"):
                extraire()
        return

    profil, _ = en_cache
    st.subheader(profil.titre_recherche, anchor=False)
    st.caption(f"{profil.formation} · rythme : {profil.rythme_alternance or 'non précisé'} · "
               f"niveau visé : {profil.niveau_diplome}")
    gauche, droite = st.columns(2, gap="large")
    with gauche:
        st.markdown("**Compétences**")
        for categorie, liste in profil.competences.items():
            st.markdown(f"{categorie} : " + " ".join(f":blue-badge[{c}]" for c in liste))
        st.markdown("**Points forts**" + "".join(f"\n- {p}" for p in profil.points_forts))
    with droite:
        st.markdown("**Expériences**")
        for experience in profil.experiences:
            st.markdown(f"**{experience.poste}**, {experience.entreprise} · *{experience.periode}*"
                        + "".join(f"\n- {r}" for r in experience.realisations))
        st.markdown("**Projets**")
        for projet in profil.projets:
            st.markdown(f"**{projet.nom}** ({projet.contexte}) · {', '.join(projet.technologies)}\n- {projet.resultat}")


def onglet_complements() -> None:
    st.caption("Projet en cours, disponibilité, appétences… Utilisé pour les emails, la notation des offres, "
               "l'entretien et le CV adapté. Reste sur ton PC, jamais versionné.")
    notes = st.text_area("Compléments", profil_module.complements(), height=280, label_visibility="collapsed",
                         placeholder="Ex. : je reprends cette année une plateforme d'imagerie médicale en microservices…")
    if st.button("Enregistrer les compléments", type="primary"):
        profil_module.enregistrer_complements(notes)
        st.toast("Compléments enregistrés : les offres seront renotées avec ce profil.")
        st.rerun()


def onglet_modele() -> None:
    if cv_modele.CHEMIN_MODELE.exists():
        st.success("Modèle en place : le CV adapté reprend exactement ce design.", icon=":material/check_circle:")
    else:
        st.caption("Exporte ton CV en HTML depuis l'outil où tu l'as créé, puis importe-le ici.")
    export = st.file_uploader("Export HTML du CV", type="html", help="Le design est conservé tel quel ; seuls les textes seront adaptés")
    if export is not None and st.button("Importer ce modèle", type="primary"):
        chemin_temporaire = cv_modele.CHEMIN_MODELE.with_suffix(".export.html")
        chemin_temporaire.write_bytes(export.getvalue())
        try:
            cv_modele.importer_export(chemin_temporaire)
            st.success("Modèle importé.")
        except cv_modele.ErreurModele as erreur:
            st.error(str(erreur))
        finally:
            chemin_temporaire.unlink(missing_ok=True)


def onglet_signature() -> None:
    st.caption("Ajoutée à la fin des emails et des relances, jamais envoyée à Claude.")
    signature = st.text_area("Signature", candidature.lire_signature(), height=140, label_visibility="collapsed")
    if st.button("Enregistrer la signature", type="primary"):
        candidature.CHEMIN_SIGNATURE.write_text(signature.strip() + "\n", encoding="utf-8")
        st.toast("Signature enregistrée")


def onglet_automatisation() -> None:
    with connexion() as c:
        execution = bd.derniere_execution(c)
        derniere_collecte = bd.derniere_collecte(c)
        du_jour = bd.preparations_du_jour(c)
    jours = ", ".join(automatisation.JOURS_NOTATION.values())
    with st.container(border=True):
        if tache_active():
            st.markdown(f"**Tâche du matin active** : collecte des offres chaque jour, notation le {jours}, relances "
                        f"par email rédigées d'avance, et Claude prépare de quoi revenir à "
                        f"**{preparation.STOCK_CIBLE} candidatures prêtes**.")
        else:
            st.markdown("**Tâche du matin inactive** : double-clique sur « Activer la collecte automatique.bat ».")
        st.caption(f"À l'ouverture de l'application, le stock est aussi complété. Plafond : "
                   f"{preparation.PREPARATIONS_MAX_JOUR} préparations par jour pour ménager le quota Claude "
                   f"({du_jour} aujourd'hui).")
        if execution:
            notation_faite = (f"{execution['offres_notees']} notée(s)" if execution["offres_notees"] is not None
                              else "pas de notation")
            preparees = (f" · {execution['entreprises_preparees']} candidature(s) préparée(s)"
                         if execution["entreprises_preparees"] is not None else "")
            st.caption(f"Dernier passage ({execution['origine']}) : {date_lisible(execution['date'])} · "
                       f"{execution['nouvelles_offres'] or 0} nouvelle(s) offre(s) · {notation_faite}{preparees}")
            if execution["erreur"]:
                st.warning(execution["erreur"][:200])

    st.caption(f"Dernière collecte : {date_lisible(derniere_collecte)}")
    with st.container(horizontal=True):
        if st.button("Collecter maintenant", icon=":material/cloud_download:",
                     help="La bonne alternance, France Travail, Welcome to the Jungle, Apec, JobTeaser, emploi "
                          "public et annuaire des entreprises (≈ 2 min 30, sans quota Claude)"):
            with st.spinner("Interrogation des API…"):
                try:
                    bilan = collecte.collecter()
                    st.toast(f"{bilan['offres']} offres dont {bilan['offres_sites']} des sites d'emploi "
                             f"({bilan['nouvelles_offres']} nouvelles), {bilan['entreprises']} entreprises "
                             f"({bilan['nouvelles_entreprises']} nouvelles)")
                    if bilan["avertissement"]:
                        st.warning(bilan["avertissement"])
                except Exception as erreur:
                    st.error(f"Échec de la collecte : {erreur}")
        noter_maintenant = st.button("Noter les nouvelles offres", icon=":material/auto_awesome:",
                                     disabled=not profil_en_cache(),
                                     help=f"Offres publiées depuis {bd.AGE_MAX_JOURS} jours au plus · quota Claude "
                                          "(≈ 1 min 30 par lot de 10)")
    if noter_maintenant:
        noter()


def page() -> None:
    entete("Profil", "Ce que Claude sait de toi, et ce qui tourne tout seul.")
    onglets = st.tabs(["Profil", "Compléments", "Modèle de CV", "Signature", "Automatisation"])
    for onglet, contenu in zip(onglets, [onglet_profil, onglet_complements, onglet_modele, onglet_signature,
                                         onglet_automatisation], strict=True):
        with onglet:
            contenu()
