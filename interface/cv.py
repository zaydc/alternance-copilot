"""CV adapté et lettre de motivation pour une cible : offre collectée, offre collée, ou entreprise visée."""

import hashlib
import json
from pathlib import Path

import streamlit as st
from pypdf import PdfReader

from interface.commun import connexion, date_lisible, entete, profil_requis
from src import bd
from src.candidat import competences
from src.candidatures.cibles import PREFIXE_ENTREPRISE, PREFIXE_EXTERNE
from src.documents import cv_adapte, cv_modele, lettre
from src.ia.llm_client import ErreurLLM

# ---------------------------------------------------------------- Affichages partagés avec la fiche entreprise

def afficher_cv_adapte(resultat, chemin_pdf: str, nom_fichier: str) -> None:
    for alerte in resultat.get("alertes", []):
        st.warning(alerte)
    if resultat.get("conseil"):
        st.info(resultat["conseil"], icon=":material/lightbulb:")
    if mots := resultat.get("mots_cles"):
        st.markdown("**Mots-clés de l'offre repris :** " + " ".join(f":blue-badge[{m}]" for m in mots))
    with open(chemin_pdf, "rb") as pdf:
        st.download_button(nom_fichier, pdf.read(), file_name=nom_fichier, mime="application/pdf", type="primary",
                           icon=":material/download:", key=f"dl-{chemin_pdf}", on_click="ignore")
    st.markdown("**Ce qui a changé**")
    for changement in resultat["changements"]:
        with st.container(border=True):
            st.caption(changement["section"])
            st.markdown(f":red[− {changement['avant']}]")
            st.markdown(f":green[+ {changement['apres']}]")
            st.caption(f"→ {changement['pourquoi']}")


def afficher_lettre(objet: str, paragraphes: list[str], chemin_pdf: str, nom_fichier: str, alerte: str | None = None) -> None:
    if alerte:
        st.warning(alerte)
    with open(chemin_pdf, "rb") as pdf:
        st.download_button(nom_fichier, pdf.read(), file_name=nom_fichier, mime="application/pdf", type="primary",
                           icon=":material/download:", key=f"dl-lettre-{chemin_pdf}", on_click="ignore")
    st.caption(f"Objet : {objet}")
    with st.container(border=True):
        st.markdown("\n\n".join(paragraphes))


def generer_lettre(cible: str) -> None:
    with st.status("Rédaction de la lettre…", expanded=True) as statut:
        try:
            resultat = lettre.adapter(cible, progression=st.write)
            statut.update(label="Lettre prête" + (" (2 pages)" if resultat.alerte else ""),
                          state="complete" if not resultat.alerte else "error")
            st.rerun()
        except ErreurLLM as erreur:
            statut.update(label="Échec", state="error")
            st.error(str(erreur))


# ---------------------------------------------------------------- Compétences absentes du CV

def lire_preuve(fichier) -> str:
    if fichier is None:
        return ""
    if fichier.name.lower().endswith(".pdf"):
        return "\n".join(page.extract_text() for page in PdfReader(fichier).pages)
    return fichier.getvalue().decode("utf-8", errors="replace")


def confirmer_competences(analyse: list[dict]) -> None:
    """Pour chaque compétence demandée par l'offre et absente du CV : l'as-tu déjà utilisée ?"""
    st.caption("Ton CV ne dit pas tout : confirme ce que tu sais vraiment faire. Rien n'est ajouté au CV sans ta réponse.")
    for competence in analyse:
        nom, declaration = competence["nom"], competence["declaration"]
        with st.container(border=True):
            st.markdown(f"**{nom}** · *{competence['importance']}* — l'offre dit : « {competence['extrait'][:120]} »")
            if declaration and not st.session_state.get(f"revoir-{nom}"):
                if declaration["statut"] == "absente":
                    st.info("Tu as indiqué ne pas l'avoir. Elle ne sera pas ajoutée au CV.")
                else:
                    st.success(f"{declaration['statut'].capitalize()} : {declaration['resume_cv']}")
                    if declaration["verdict"]:
                        st.caption(declaration["verdict"])
                st.button("Modifier ma réponse", key=f"modif-{nom}", type="tertiary",
                          on_click=lambda n=nom: st.session_state.update({f"revoir-{n}": True}))
                continue

            reponse = st.segmented_control(f"As-tu déjà utilisé {nom} ?", ["Oui", "Non"], key=f"reponse-{nom}")
            if reponse == "Non":
                if st.button("Enregistrer", key=f"non-{nom}"):
                    competences.declarer_absente(nom)
                    st.session_state.pop(f"revoir-{nom}", None)
                    st.rerun()
            elif reponse == "Oui":
                with st.form(f"preuve-{nom}", border=False):
                    description = st.text_area("Où et comment ? (projet, contexte, ce que tu as fait)", key=f"desc-{nom}",
                                               placeholder="Ex. : projet perso d'API REST en Spring Boot, 3 entités, tests JUnit…")
                    lien = st.text_input("Lien (GitHub, démo…) — facultatif", key=f"lien-{nom}")
                    fichier = st.file_uploader("Fichier de preuve — facultatif", key=f"fichier-{nom}",
                                               type=["pdf", "md", "txt", "py", "java", "js", "ts", "json", "xml", "yml"])
                    if st.form_submit_button("Vérifier et enregistrer", type="primary"):
                        if len((description or "").strip()) < 20:
                            st.error("Décris un peu plus précisément (au moins une phrase).")
                        else:
                            with st.spinner("Claude examine ta preuve…"):
                                try:
                                    verdict = competences.confirmer(nom, description, lien, lire_preuve(fichier))
                                    st.session_state.pop(f"revoir-{nom}", None)
                                    (st.success if verdict.convaincant else st.warning)(verdict.remarque)
                                    st.rerun()
                                except ErreurLLM as erreur:
                                    st.error(str(erreur))


# ---------------------------------------------------------------- Page

def coller_une_offre() -> None:
    """Offre trouvée ailleurs (LinkedIn, site d'entreprise…) : elle est ensuite traitée comme une offre collectée."""
    with st.expander("Coller une offre trouvée ailleurs", icon=":material/content_paste:"):
        with st.form("offre-collee", border=False):
            colonnes = st.columns(2)
            titre = colonnes[0].text_input("Intitulé du poste *", placeholder="Alternance développeur full stack")
            entreprise = colonnes[1].text_input("Entreprise", placeholder="Nom de l'entreprise")
            lien = st.text_input("Lien vers l'offre", placeholder="https://...")
            texte = st.text_area("Texte de l'offre *", height=220,
                                 placeholder="Colle ici l'annonce complète : missions, profil recherché, technologies…")
            if st.form_submit_button("Enregistrer cette offre", type="primary"):
                if not titre.strip() or len(texte.strip()) < 100:
                    st.error("Il faut au moins l'intitulé et le texte de l'offre (100 caractères minimum).")
                    return
                identifiant = PREFIXE_EXTERNE + hashlib.sha256(texte.encode("utf-8")).hexdigest()[:10]
                with connexion() as c:
                    bd.enregistrer_offre_externe(c, {
                        "id": identifiant, "titre": titre.strip(), "entreprise": entreprise.strip() or None,
                        "lien": lien.strip() or None, "texte": texte.strip()})
                st.session_state.cv_cible = identifiant
                st.toast("Offre enregistrée : analyse les compétences, puis génère le CV.")
                st.rerun()


def cibles() -> dict[str, str]:
    """Libellé affiché → identifiant de la cible (offre collée, entreprise, offre collectée)."""
    with connexion() as c:
        options = {f"{o['titre'][:60]}" + (f" · {o['entreprise']}" if o["entreprise"] else "") + " · offre collée": o["id"]
                   for o in bd.offres_externes(c)}
        options |= {f"{e['nom'][:60]} · candidature spontanée": PREFIXE_ENTREPRISE + e["id"]
                    for e in bd.entreprises_recherchees(c)}
        options |= {f"{o['titre'][:70]}" + (f" · {o['score']}/100" if o["score"] is not None else ""): o["id"]
                    for o in bd.offres_actives(c)}
    return options


def page() -> None:
    entete("CV et lettre", "Ton CV réécrit pour une offre ou une entreprise, dans le même design, avec la lettre de "
                           "motivation si le formulaire en demande une. Claude reformule, il n'invente rien.")
    if not profil_requis():
        return
    if not cv_modele.CHEMIN_MODELE.exists():
        st.warning("Il manque le **modèle HTML** de ton CV (l'export de ton outil de design) : importe-le dans **Profil**.")
        return

    coller_une_offre()
    options = cibles()
    if not options:
        st.info("Aucune offre : attends la collecte du matin, ou colle une offre ci-dessus.")
        return
    # Cible choisie depuis une autre page (bouton « Adapter mon CV » d'une offre) ou une offre qu'on vient de coller
    if (cible_demandee := st.session_state.pop("cv_cible", None)) in options.values():
        st.session_state["cv-offre"] = next(libelle for libelle, i in options.items() if i == cible_demandee)
    libelle = st.selectbox("Pour quelle offre ou entreprise ?", list(options), key="cv-offre")
    offre_id = options[libelle]

    with st.container(border=True):
        st.markdown("#### 1. Compétences demandées, absentes de ton CV")
        if st.button("Analyser l'offre", icon=":material/fact_check:", help="Compare l'offre à ton profil (quota Claude)"):
            with st.spinner("Claude compare l'offre à ton profil…"):
                try:
                    st.session_state[f"analyse-{offre_id}"] = competences.analyser_offre(offre_id)
                except ErreurLLM as erreur:
                    st.error(str(erreur))
        if st.session_state.get(f"analyse-{offre_id}"):
            confirmer_competences(competences.analyser_offre(offre_id))  # relit les déclarations à jour (en cache)

    with connexion() as c:
        precedents = bd.cv_adaptes(c, offre_id)
    with st.container(border=True):
        st.markdown("#### 2. CV adapté")
        st.caption("Seuls les textes changent : le design, tes coordonnées, tes dates et tes chiffres restent intacts."
                   + (" Pour une candidature spontanée, Claude s'appuie sur la recherche déjà faite sur l'entreprise."
                      if offre_id.startswith(PREFIXE_ENTREPRISE) else ""))
        if st.button("Regénérer le CV" if precedents else "Générer le CV adapté", type="primary",
                     icon=":material/auto_awesome:", help="1 à 4 min : réécriture, contrôle de la mise en page, PDF"):
            with st.status("Adaptation du CV…", expanded=True) as statut:
                try:
                    cv_adapte.adapter(offre_id, progression=st.write)
                    statut.update(label="CV adapté prêt", state="complete")
                    st.rerun()
                except (ErreurLLM, cv_modele.ErreurModele) as erreur:
                    statut.update(label="Échec", state="error")
                    st.error(str(erreur))
        for version in precedents:
            with st.expander(date_lisible(version["date"]) + (" · dernière version" if version is precedents[0] else ""),
                             expanded=version is precedents[0]):
                if not Path(version["chemin_pdf"]).exists():
                    st.warning("Le fichier PDF a été supprimé.")
                    continue
                afficher_cv_adapte({"changements": json.loads(version["changements"]),
                                    "alertes": json.loads(version["alertes"]), "conseil": version["conseil"]},
                                   version["chemin_pdf"], cv_adapte.nom_fichier(offre_id))

    with connexion() as c:
        lettres = bd.lettres_adaptees(c, offre_id)
    with st.container(border=True):
        st.markdown("#### 3. Lettre de motivation")
        st.caption("Une page, à partir du même profil et de la même cible.")
        if st.button("Regénérer la lettre" if lettres else "Rédiger la lettre", icon=":material/edit_document:",
                     help="≈ 20 à 40 s : rédaction par Claude, mise en page, PDF d'une page"):
            generer_lettre(offre_id)
        if lettres:
            derniere = lettres[0]
            st.caption(f"Rédigée le {date_lisible(derniere['date'])}"
                       + (f" · {len(lettres)} versions" if len(lettres) > 1 else ""))
            if Path(derniere["chemin_pdf"]).exists():
                afficher_lettre(derniere["objet"], json.loads(derniere["paragraphes"]), derniere["chemin_pdf"],
                                lettre.nom_fichier(offre_id))
            else:
                st.warning("Le fichier PDF a été supprimé : regénère-la.")

    with connexion() as c:
        tous = bd.tous_cv_adaptes(c)
    if tous:
        with st.expander(f"Tous mes CV générés ({len(tous)} derniers)", icon=":material/folder:"):
            for version in tous:
                colonnes = st.columns([4, 2], vertical_alignment="center")
                colonnes[0].markdown(f"**{version['cible'][:60]}** · {date_lisible(version['date'])}")
                if Path(version["chemin_pdf"]).exists():
                    with open(version["chemin_pdf"], "rb") as pdf:
                        colonnes[1].download_button("Télécharger", pdf.read(), on_click="ignore",
                                                    file_name=cv_adapte.nom_fichier(version["offre_id"], version["cible"]),
                                                    mime="application/pdf", key=f"tous-{version['id']}")
                else:
                    colonnes[1].caption("fichier supprimé")
