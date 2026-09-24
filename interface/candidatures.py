"""Candidatures spontanées.

- « À envoyer » : les candidatures préparées par Claude défilent une par une. Tout tient sur un écran (ce que fait
  l'entreprise, le message, le destinataire déjà choisi, le CV joint) : relire, envoyer, la suivante s'affiche.
  En mode « Envoi groupé », les emails prêts à une adresse sûre se relisent en liste et partent en un clic.
- « Entreprises » : toutes les entreprises, filtrables, pour choisir lesquelles faire préparer ou en ouvrir une.

Aucun appel à Claude à l'affichage : le destinataire et le canal sont choisis par des règles (contacts.py).
"""

import json
import os
import re
import time
from pathlib import Path

import streamlit as st

from interface.commun import (aller_a, aujourd_hui, completer_stock, connexion, date_lisible, entete,
                              libelle_effectif, pluriel, profil_requis)
from interface.cv import afficher_cv_adapte, afficher_lettre, generer_lettre
from src import (assistant, candidature, collecte, contacts, cv_adapte, cv_modele, envoi, hunter, lettre,
                 preparation, prospeo, stockage)
from src.llm_client import ErreurLLM
from src.profil import CHEMIN_CV, profil_en_cache

ADRESSE_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", re.IGNORECASE)
SALUTATION_GENERIQUE = re.compile(r"^\s*Madame\s*,\s*Monsieur\s*,?", re.IGNORECASE)

# Canal conseillé, dans l'ordre où la file propose les candidatures : les plus rapides à envoyer d'abord
CANAUX = {"email": "Par email", "site": "Sur leur site", "contact": "Contact à trouver"}
COULEURS_CANAL = {"email": "blue", "site": "violet", "contact": "orange"}
OUTILS = ["Contacts", "LinkedIn", "Lettre", "CV adapté", "Refaire"]
A_PREPARER_EN_PLUS = 5
PAUSE_ENTRE_ENVOIS = 5  # secondes entre deux emails d'un envoi groupé : une rafale ressemble à du spam

# Candidature envoyée sans passer par l'application : le canal suffit, pas besoin de destinataire
CANAUX_HORS_APP = {
    "Formulaire du site": ("formulaire", "formulaire du site"),
    "LinkedIn": ("linkedin", "candidature LinkedIn"),
    "Email envoyé à la main": ("email", "email hors application"),
    "Plateforme d'offres": ("offre", "plateforme de l'offre"),
    "Autre": ("autre", "non précisé"),
}


# ---------------------------------------------------------------- Données d'une candidature

def dossier(c, entreprise) -> dict:
    """Tout ce qu'il faut pour candidater : dernier email rédigé, adresses classées, canal conseillé."""
    emails = stockage.emails_entreprise(c, entreprise["id"])
    email = emails[0] if emails else None
    trouvees = hunter.resultats_connus(entreprise["id"], c)
    recommandation = stockage.recommandation_contact(c, entreprise["id"])
    adresses = contacts.adresses_classees(json.loads(email["emails_publics"]) if email else [], trouvees,
                                          recommandation["email"] if recommandation else None)
    # Une adresse sûre d'abord ; sinon le site plutôt qu'une adresse douteuse ; sinon l'adresse douteuse, à choisir
    if adresses and adresses[0]["sure"]:
        canal = "email"
    elif email and (email["page_carrieres"] or email["site_web"] or json.loads(email["offres_alternance"] or "[]")):
        canal = "site"
    else:
        canal = "email" if adresses else "contact"
    return {"entreprise": entreprise, "email": email, "versions": len(emails), "trouvees": trouvees,
            "adresses": adresses, "canal": canal}


def charger_file() -> list[dict]:
    with connexion() as c:
        return [dossier(c, e) for e in stockage.lister_entreprises(c) if preparation.a_envoyer(e)]


def ordonner(file: list[dict]) -> list[dict]:
    """Canal le plus rapide d'abord, puis la plus proche ; les candidatures passées reviennent en fin de file."""
    passees = st.session_state.setdefault("passees", [])

    def cle(d):
        identifiant = d["entreprise"]["id"]
        return (passees.index(identifiant) if identifiant in passees else -1, list(CANAUX).index(d["canal"]),
                d["entreprise"]["distance_km"])

    return sorted(file, key=cle)


def nom_contact(trouvees: list[dict], adresse: str | None) -> str | None:
    """« Prénom Nom » du contact trouvé par annuaire à cette adresse, si son nom est connu (pas un contact@)."""
    contact = next((t for t in trouvees if adresse and t["email"].lower() == adresse.lower()), None)
    return contact["poste"].split(" · ")[0] if contact and " · " in contact["poste"] else None


def personnaliser_salutation(corps: str, nom: str | None) -> str:
    """« Madame, Monsieur » → « Bonjour Prénom Nom » quand on connaît le destinataire : sinon l'email sonne faux."""
    return SALUTATION_GENERIQUE.sub(f"Bonjour {nom},", corps, count=1) if nom else corps


def cv_a_joindre(entreprise) -> tuple[Path, str, bool] | None:
    """(fichier, nom de la pièce jointe, adapté ?) : le CV adapté à l'entreprise s'il existe, sinon le CV du profil."""
    cible = assistant.PREFIXE_ENTREPRISE + entreprise["id"]
    with connexion() as c:
        versions = stockage.cv_adaptes(c, cible)
    if versions and Path(versions[0]["chemin_pdf"]).exists():
        return Path(versions[0]["chemin_pdf"]), cv_adapte.nom_fichier(cible, entreprise["nom"]), True
    if CHEMIN_CV.exists():
        return CHEMIN_CV, cv_adapte.nom_fichier(cible, entreprise["nom"]), False
    return None


# ---------------------------------------------------------------- Actions

def inscrire(d: dict, canal: str, destinataire: str) -> None:
    """Entre la candidature dans le suivi : c'est ce qui déclenche la relance à J+7."""
    with connexion() as c:
        stockage.enregistrer_candidature(c, {
            "entreprise_id": d["entreprise"]["id"], "email_id": d["email"]["id"] if d["email"] else None,
            "nom": d["entreprise"]["nom"], "destinataire": destinataire, "canal": canal})


def deja_envoyee(d: dict, destinataire: str):
    """Candidature déjà enregistrée pour cette adresse (on n'écrit jamais deux fois à la même personne), ou None."""
    with connexion() as c:
        return next((x for x in stockage.candidatures(c, entreprise_id=d["entreprise"]["id"])
                     if x["destinataire"] == destinataire), None)


def enregistrer(d: dict, canal: str, destinataire: str, message: str, dans_la_file: bool) -> None:
    """Entre la candidature dans le suivi et, dans la file, passe à la suivante."""
    inscrire(d, canal, destinataire)
    st.toast(f"{message} · relance proposée dans {stockage.DELAI_RELANCE_JOURS} jours", icon=":material/check_circle:")
    if dans_la_file:
        st.session_state.pop("courante", None)
        completer_stock()
    st.rerun()


def envoyer(d: dict, destinataire: str | None, objet: str, texte: str, cv, dans_la_file: bool) -> None:
    destinataire = (destinataire or "").strip()
    if not ADRESSE_EMAIL.fullmatch(destinataire):
        st.error("Indique une adresse email valide.")
        return
    if deja := deja_envoyee(d, destinataire):
        st.error(f"Déjà envoyée à {destinataire} le {date_lisible(deja['date_envoi'])}.")
        return
    with st.spinner(f"Envoi à {destinataire} par Outlook…"):
        try:
            envoi.envoyer(destinataire, objet, texte, piece_jointe=cv[0] if cv else None, nom_piece=cv[1] if cv else None)
        except envoi.ErreurEnvoi as erreur:
            st.error(str(erreur))
            return
    enregistrer(d, "email", destinataire, f"Envoyée à {destinataire}", dans_la_file)


def passer(entreprise_id: str) -> None:
    passees = st.session_state.setdefault("passees", [])
    if entreprise_id in passees:
        passees.remove(entreprise_id)
    passees.append(entreprise_id)
    st.session_state.pop("courante", None)


def ecarter(entreprise_ids: list[str], dans_la_file: bool = False) -> None:
    with connexion() as c:
        stockage.ecarter_entreprises(c, entreprise_ids)
    st.toast(f"{pluriel(len(entreprise_ids), 'entreprise')} écartée(s) : plus proposée(s)", icon=":material/block:")
    if dans_la_file:
        st.session_state.pop("courante", None)
        completer_stock()


def mettre_en_preparation(entreprise_ids: list[str]) -> None:
    with connexion() as c:
        stockage.demander_preparations(c, entreprise_ids)
    preparation.lancer_en_arriere_plan()
    st.session_state.version_tableau = st.session_state.get("version_tableau", 0) + 1  # vide la sélection
    st.toast(f"{pluriel(len(entreprise_ids), 'entreprise')} en préparation : ≈ 1 min 30 chacune, en arrière-plan",
             icon=":material/auto_awesome:")


def preparer_en_plus() -> None:
    with connexion() as c:
        entreprise_ids = preparation.selection_automatique(c, A_PREPARER_EN_PLUS)
    if entreprise_ids:
        mettre_en_preparation(entreprise_ids)
    else:
        st.toast("Aucune entreprise de 50 salariés et plus à préparer : choisis-en dans « Entreprises »")


# ---------------------------------------------------------------- Page « À envoyer »

def page_a_envoyer() -> None:
    entete("À envoyer", "Les candidatures spontanées préparées par Claude, une par une : relis, envoie, "
                        "la suivante s'affiche.")
    if not profil_requis():
        return
    file = ordonner(charger_file())
    with connexion() as c:
        etat = stockage.etat_preparations(c)
        envoyees = sum(aujourd_hui(x["date_envoi"]) for x in stockage.candidatures(c))
        relances = len(stockage.candidatures_a_relancer(c))

    with st.container(horizontal=True, vertical_alignment="center"):
        st.markdown(f"**{len(file)}** prête{'s' if len(file) > 1 else ''} · "
                    f"**{envoyees}** envoyée{'s' if envoyees > 1 else ''} aujourd'hui")
        st.space("stretch")
        if relances and st.button(f"{pluriel(relances, 'relance')} à faire", icon=":material/reply:", type="tertiary"):
            aller_a("suivi")
        st.button(f"Préparer {A_PREPARER_EN_PLUS} de plus", icon=":material/auto_awesome:", type="tertiary",
                  on_click=preparer_en_plus, help="Recherche, email et CV adapté par Claude, en arrière-plan "
                                                  "(≈ 1 min 30 chacune, utilise le quota)")
    file_active = bool(etat.get("en cours") or etat.get("en attente"))
    st.fragment(suivi_preparation, run_every=10 if file_active else None)(bool(file))
    if bilan := st.session_state.pop("bilan_groupe", None):
        if bilan["envoyes"]:
            st.success(f"{pluriel(len(bilan['envoyes']), 'email envoyé', 'emails envoyés')} : "
                       f"{', '.join(bilan['envoyes'])} · relances proposées dans {stockage.DELAI_RELANCE_JOURS} jours",
                       icon=":material/check_circle:")
        for echec in bilan["echecs"]:
            st.error(echec)

    if not file:
        with st.container(border=True):
            if file_active:
                st.markdown("**Claude prépare les prochaines candidatures.** Elles s'afficheront ici d'elles-mêmes.")
            else:
                st.markdown("**Rien à envoyer pour l'instant.** Claude prépare chaque matin de quoi revenir à "
                            f"{preparation.STOCK_CIBLE} candidatures prêtes ; tu peux aussi en demander maintenant.")
                if st.button("Choisir des entreprises", icon=":material/apartment:"):
                    aller_a("entreprises")
        return

    groupables = [d for d in file if envoyable_en_groupe(d)]
    if envoi.configure() and groupables:
        mode = st.segmented_control(
            "Mode", ["une", "groupe"], default="une", required=True, key="mode_envoi", label_visibility="collapsed",
            format_func=lambda m: "Une par une" if m == "une" else f"Envoi groupé ({pluriel(len(groupables), 'email')})")
        if mode == "groupe":
            envoi_groupe(groupables)
            return

    comptes = {canal: sum(d["canal"] == canal for d in file) for canal in CANAUX}
    options = ["toutes"] + [canal for canal in CANAUX if comptes[canal]]
    with st.container(horizontal=True, vertical_alignment="center"):
        filtre = st.segmented_control(
            "Canal", options, default="toutes", required=True, key="filtre_canal", label_visibility="collapsed",
            format_func=lambda o: f"Toutes ({len(file)})" if o == "toutes" else f"{CANAUX[o]} ({comptes[o]})")
        visibles = [d for d in file if filtre in (None, "toutes") or d["canal"] == filtre]
        ids = [d["entreprise"]["id"] for d in visibles]
        if st.session_state.get("courante") not in ids:
            st.session_state.courante = ids[0]
        rang = ids.index(st.session_state.courante)
        st.space("stretch")
        noms = {d["entreprise"]["id"]: d["entreprise"]["nom"] for d in visibles}
        choix = st.selectbox("Aller à", ids, index=rang, format_func=lambda i: f"{ids.index(i) + 1}. {noms[i]}",
                             label_visibility="collapsed", width=320)
    if choix != st.session_state.courante:
        st.session_state.courante = choix
        st.rerun()
    carte(visibles[rang], dans_la_file=True)


# ---------------------------------------------------------------- Envoi groupé

def envoyable_en_groupe(d: dict) -> bool:
    """Seuls les emails dont l'adresse est sûre partent en groupe : une adresse douteuse se choisit à la main."""
    return d["canal"] == "email" and d["adresses"][0]["sure"]


def envoi_groupe(groupables: list[dict]) -> None:
    """Les emails prêts en liste : on relit, on décoche ce qui doit attendre, un clic (et une confirmation) envoie."""
    st.caption(f"Emails prêts à une adresse sûre, envoyés tels quels avec le CV joint, depuis "
               f"{os.environ['OUTLOOK_ADRESSE']}. Pour retoucher un email, décoche-le et passe par « Une par une ». "
               "Un message générique (rien de fiable trouvé sur l'entreprise) est décoché d'office.")
    barre = st.container()
    choisis = [d for d in groupables if ligne_groupe(d)]
    with barre:
        if st.session_state.get("confirmer_groupe") and choisis:
            confirmation_groupe(choisis)
            return
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"**{len(choisis)}** coché{'s' if len(choisis) > 1 else ''} sur {len(groupables)}")
            st.space("stretch")
            st.button(f"Envoyer {pluriel(len(choisis), 'email')}" if choisis else "Envoyer", type="primary",
                      icon=":material/send:", disabled=not choisis, key="envoyer-groupe",
                      on_click=lambda: st.session_state.update(confirmer_groupe=True))


def ligne_groupe(d: dict) -> bool:
    """Une ligne de la liste ; renvoie vrai si l'email est coché."""
    entreprise, email, adresse = d["entreprise"], d["email"], d["adresses"][0]
    objet, texte, _, _ = message_prepare(d, adresse["adresse"])
    cv = cv_a_joindre(entreprise)
    with st.container(border=True):
        coche = st.checkbox(f"**{entreprise['nom']}** · {(entreprise['ville'] or '').title()} · "
                            f"{entreprise['distance_km']:.1f} km", value=bool(email["personnalise"]),
                            key=f"groupe-{entreprise['id']}")
        details = [f"à {adresse['adresse']}", f"« {objet} »",
                   "CV adapté joint" if cv and cv[2] else "CV habituel joint" if cv else "sans CV"]
        if not email["personnalise"]:
            details.append(":orange[message générique, à relire]")
        st.caption(" · ".join(details))
        with st.expander("Lire l'email"):
            st.code(texte, language=None, wrap_lines=True)
    return coche


def confirmation_groupe(choisis: list[dict]) -> None:
    with st.container(border=True):
        st.markdown(f"**{pluriel(len(choisis), 'email va', 'emails vont')} partir depuis "
                    f"{os.environ['OUTLOOK_ADRESSE']}, sans retour possible :**")
        st.markdown("\n".join(f"- {d['entreprise']['nom']} → {d['adresses'][0]['adresse']}" for d in choisis))
        st.caption(f"Environ {PAUSE_ENTRE_ENVOIS + 5} s par email : une pause sépare deux envois.")
        with st.container(horizontal=True):
            confirme = st.button(f"Confirmer l'envoi de {pluriel(len(choisis), 'email')}", type="primary",
                                 icon=":material/send:", key="confirmer-envoi-groupe")
            st.button("Annuler", key="annuler-envoi-groupe", on_click=lambda: st.session_state.pop("confirmer_groupe", None))
    if confirme:
        envoyer_groupe(choisis)


def envoyer_groupe(choisis: list[dict]) -> None:
    """Envoie les emails un par un par Outlook et enregistre chaque candidature ; un échec n'arrête pas les suivants."""
    envoyes, echecs = [], []
    with st.status(f"Envoi de {pluriel(len(choisis), 'email')}…", expanded=True) as statut, envoi.outlook_ouvert():
        for rang, d in enumerate(choisis):
            nom, destinataire = d["entreprise"]["nom"], d["adresses"][0]["adresse"]
            if deja_envoyee(d, destinataire):
                echecs.append(f"{nom} : déjà envoyée à {destinataire}, pas renvoyée")
                continue
            objet, texte, _, _ = message_prepare(d, destinataire)
            cv = cv_a_joindre(d["entreprise"])
            try:
                envoi.envoyer(destinataire, objet, texte, piece_jointe=cv[0] if cv else None,
                              nom_piece=cv[1] if cv else None)
            except envoi.ErreurEnvoi as erreur:
                echecs.append(f"{nom} : {erreur}")
                st.write(f":red[✗] {nom} : {erreur}")
                continue
            inscrire(d, "email", destinataire)
            envoyes.append(nom)
            st.write(f":green[✓] {nom} → {destinataire}")
            if rang < len(choisis) - 1:
                time.sleep(PAUSE_ENTRE_ENVOIS)
        statut.update(label=f"{len(envoyes)} envoyé(s) sur {len(choisis)}", state="error" if echecs else "complete")
    st.session_state.bilan_groupe = {"envoyes": envoyes, "echecs": echecs}
    st.session_state.pop("confirmer_groupe", None)
    completer_stock()  # des candidatures sont parties : Claude prépare de quoi revenir au stock visé
    st.rerun()


def suivi_preparation(file_affichee: bool) -> None:
    """Avancement de la préparation en arrière-plan, rafraîchi toutes les 10 s tant qu'elle travaille."""
    with connexion() as c:
        etat = stockage.etat_preparations(c)
    en_attente = etat.get("en attente", 0)
    if etat.get("en cours"):
        st.caption(f":material/progress_activity: Claude prépare **{etat['nom_en_cours']}** (recherche, email, "
                   f"CV adapté) · {en_attente} en attente · tu peux fermer l'application, il continue")
    elif en_attente:
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            # Le message brut de Claude (limite atteinte, sortie invalide…) est long : il est dans l'infobulle
            st.caption(f":material/pause_circle: {en_attente} en attente de préparation"
                       + (" · limite Claude atteinte, reprise plus tard" if etat["raison_attente"] else ""),
                       help=etat["raison_attente"], width="content")
            if st.button("Relancer", type="tertiary", key="relancer-preparation", icon=":material/play_arrow:"):
                preparation.lancer_en_arriere_plan()
                st.rerun()
    # Une préparation vient de se terminer alors que rien n'était affiché : on recharge pour la montrer.
    # Pas quand une candidature est ouverte : on ne recharge pas la page sous les yeux de l'utilisateur
    terminees = etat.get("prête", 0) + etat.get("échec", 0)
    if st.session_state.setdefault("preparations_terminees", terminees) != terminees:
        st.session_state.preparations_terminees = terminees
        if not file_affichee:
            st.rerun(scope="app")


# ---------------------------------------------------------------- Carte d'une candidature

def carte(d: dict, dans_la_file: bool) -> None:
    """Une entreprise et tout ce qu'il faut pour lui écrire, selon où elle en est."""
    entreprise, email = d["entreprise"], d["email"]
    with connexion() as c:
        envoyees = stockage.candidatures(c, entreprise_id=entreprise["id"])
    with st.container(border=True):
        en_tete(d)
        for envoyee in envoyees:
            st.success(f"Candidature envoyée le {date_lisible(envoyee['date_envoi'])} ({envoyee['canal']} : "
                       f"{envoyee['destinataire']}) · statut : **{envoyee['statut']}**", icon=":material/check_circle:")
        if entreprise["preparation"] == "écartée":
            st.info("Écartée : elle n'est plus proposée.", icon=":material/block:")
            if st.button("La remettre dans la liste", key=f"retablir-{entreprise['id']}"):
                with connexion() as c:
                    stockage.retablir_entreprise(c, entreprise["id"])
                st.rerun()
        elif entreprise["preparation"] in ("en attente", "en cours"):
            st.fragment(attente_preparation, run_every=10)(entreprise["id"])
        elif email is None:
            a_preparer(d)
        elif envoyees:
            with st.expander("Écrire à un autre contact"):
                composer(d, dans_la_file)
        else:
            composer(d, dans_la_file)
    outils(d)


def en_tete(d: dict) -> None:
    entreprise = d["entreprise"]
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.subheader(entreprise["nom"], anchor=False, width="content")
        if d["email"] and preparation.a_envoyer(entreprise):
            st.badge(CANAUX[d["canal"]], color=COULEURS_CANAL[d["canal"]])
        if entreprise["categorie"]:
            st.badge(entreprise["categorie"], color="gray")
    details = [(entreprise["ville"] or "ville inconnue").title(), f"{entreprise['distance_km']:.1f} km",
               libelle_effectif(entreprise["taille"]), entreprise["secteur"]]
    st.caption(" · ".join(x for x in details if x))


def attente_preparation(entreprise_id: str) -> None:
    with connexion() as c:
        statut = stockage.statut_preparation(c, entreprise_id)
    if statut not in ("en attente", "en cours"):
        st.rerun(scope="app")
    st.info("Claude prépare cette candidature (recherche, email, CV adapté)…" if statut == "en cours"
            else "En file d'attente : Claude la préparera après les précédentes.", icon=":material/hourglass_top:")


def a_preparer(d: dict) -> None:
    entreprise = d["entreprise"]
    if entreprise["preparation"] == "échec":
        st.error(f"La préparation a échoué : {entreprise['erreur_preparation']}")
    st.markdown("Claude n'a pas encore préparé cette candidature : recherche sur l'entreprise, contacts publiés, "
                "email et CV adaptés.")
    with st.container(horizontal=True):
        if profil_en_cache():
            st.button("Préparer avec Claude", type="primary", icon=":material/auto_awesome:",
                      on_click=mettre_en_preparation, args=([entreprise["id"]],),
                      help="≈ 1 min 30, en arrière-plan : tu peux continuer pendant ce temps (utilise le quota)")
        autres_canaux(d, dans_la_file=False)
        st.button("Pas pour moi", icon=":material/block:", type="tertiary", key=f"ecarter-{entreprise['id']}",
                  on_click=ecarter, args=([entreprise["id"]],))


def composer(d: dict, dans_la_file: bool) -> None:
    """Message à gauche, action à droite. Le destinataire (à droite) se choisit avant d'écrire le message (à gauche) :
    la salutation et la mention RGPD en dépendent."""
    gauche, droite = st.columns([3, 2], gap="large")
    destinataire = objet = texte = None
    if d["canal"] == "email":
        with droite:
            destinataire = choisir_destinataire(d)
    with gauche:
        contexte(d["email"])
        if d["canal"] == "email":
            objet, texte = message_email(d, destinataire)
        else:
            message_a_copier(d)
    with droite:
        if d["canal"] == "email":
            actions_email(d, destinataire, objet, texte, dans_la_file)
        elif d["canal"] == "site":
            actions_site(d, dans_la_file)
        else:
            actions_contact(d, dans_la_file)
        st.divider()
        with st.container(horizontal=True, vertical_alignment="center"):
            if dans_la_file:
                st.button("Passer", icon=":material/skip_next:", shortcut="P", on_click=passer,
                          args=(d["entreprise"]["id"],), help="La garder pour plus tard : elle revient en fin de file")
            st.button("Pas pour moi", icon=":material/block:", type="tertiary", key=f"ecarter-{d['entreprise']['id']}",
                      on_click=ecarter, args=([d["entreprise"]["id"]], dans_la_file),
                      help="Elle sort de la file et ne sera plus proposée")
            autres_canaux(d, dans_la_file)


def contexte(email) -> None:
    st.markdown(f"**Ce qu'ils font.** {email['ce_que_fait']}")
    offres = json.loads(email["offres_alternance"] or "[]")
    if offres:
        st.success("**Offres d'alternance ouvertes sur leur site** : y postuler a plus de chances d'aboutir.\n"
                   + "\n".join(f"- [{o['titre']}]({o['url']})" for o in offres), icon=":material/work:")
    if not email["personnalise"]:
        st.warning("Claude n'a rien trouvé de fiable sur cette entreprise : message générique, à personnaliser.",
                   icon=":material/edit_note:")


def sources(email) -> str:
    liens = json.loads(email["sources"])
    return "Sources : " + " · ".join(f"[{i}]({url})" for i, url in enumerate(liens, 1)) if liens else "Aucune source"


def choisir_destinataire(d: dict) -> str | None:
    par_adresse = {a["adresse"]: a for a in d["adresses"]}
    sure = d["adresses"][0]["sure"]
    choix = st.selectbox("Destinataire", list(par_adresse), index=0 if sure else None, accept_new_options=True,
                         key=f"destinataire-{d['email']['id']}", placeholder="Choisis ou saisis une adresse")
    if adresse := par_adresse.get(choix):
        st.caption(adresse["detail"] + (f" · [source]({adresse['source']})" if adresse["source"] else ""))
    elif choix:
        st.caption("Adresse saisie à la main")
    elif not sure:
        st.caption(":orange[Aucune adresse sûre : celles proposées ne sont pas vérifiées, choisis en connaissance de "
                   "cause, ou cherche mieux avec l'outil **Contacts**.]")
    return choix


def message_prepare(d: dict, destinataire: str | None) -> tuple[str, str, str | None, bool]:
    """(objet, texte signé, nom du contact, adresse trouvée par un annuaire ?) tels qu'ils partiront : salutation
    nominative si le contact est connu, mention RGPD si l'adresse ne vient pas de l'entreprise (art. 14)."""
    email = d["email"]
    adresse = next((a for a in d["adresses"] if a["adresse"] == destinataire), None)
    annuaire = bool(adresse and adresse["annuaire"])
    nom = nom_contact(d["trouvees"], destinataire)
    corps = personnaliser_salutation(email["corps"], nom)
    if annuaire:
        corps = f"{corps}\n\n{hunter.MENTION_RGPD}"
    return email["objet"], f"{corps}\n\n{candidature.lire_signature()}", nom, annuaire


def message_email(d: dict, destinataire: str | None) -> tuple[str, str]:
    """Objet et message modifiables ; le message est reconstruit si le destinataire change."""
    email = d["email"]
    objet, texte, nom, annuaire = message_prepare(d, destinataire)
    objet = st.text_input("Objet", objet, key=f"objet-{email['id']}")
    texte = st.text_area("Message", texte, height=360, key=f"texte-{email['id']}-{destinataire}")
    notes = [f"{len(email['corps'].split())} mots"]
    if nom:
        notes.append(f"salutation adressée à {nom}")
    if annuaire:
        notes.append("mention RGPD ajoutée (adresse trouvée par un annuaire)")
    st.caption(" · ".join(notes) + f" · {sources(email)}")
    return objet, texte


def message_a_copier(d: dict) -> None:
    email = d["email"]
    if d["canal"] == "site":
        st.markdown("**Message** · à coller dans le formulaire de candidature du site, s'il en a un")
    else:
        st.markdown("**Email préparé** · à envoyer dès que tu as une adresse (outil **Contacts** ci-dessous)")
    st.code(email["corps"], language=None, wrap_lines=True)
    st.caption(f"{len(email['corps'].split())} mots · {sources(email)}")


def piece_jointe(entreprise, cle: str) -> tuple | None:
    """Case « joindre le CV » et bouton pour l'ouvrir ; renvoie le CV à joindre, ou None."""
    cv = cv_a_joindre(entreprise)
    if cv is None:
        st.caption("Aucun CV à joindre : importe-le dans **Profil**.")
        return None
    fichier, nom, adapte = cv
    joindre = st.checkbox(f"Joindre {'le CV adapté' if adapte else 'mon CV (pas de CV adapté)'}", value=True,
                          key=f"joindre-{cle}")
    st.download_button(nom, fichier.read_bytes(), file_name=nom, mime="application/pdf", type="tertiary",
                       icon=":material/picture_as_pdf:", key=f"voir-cv-{cle}", on_click="ignore")
    return cv if joindre else None


def envoyee_a_la_main(d: dict, destinataire: str | None, dans_la_file: bool) -> None:
    destinataire = (destinataire or "").strip()
    if ADRESSE_EMAIL.fullmatch(destinataire):
        enregistrer(d, "email", destinataire, "Candidature enregistrée", dans_la_file)
    else:
        st.error("Indique une adresse email valide.")


def actions_email(d: dict, destinataire: str | None, objet: str, texte: str, dans_la_file: bool) -> None:
    cle = str(d["email"]["id"])
    cv = piece_jointe(d["entreprise"], cle)
    if envoi.configure():
        if st.button("Envoyer", type="primary", icon=":material/send:", width="stretch", key=f"envoyer-{cle}",
                     help=f"Depuis {os.environ['OUTLOOK_ADRESSE']}, par Outlook"):
            envoyer(d, destinataire, objet, texte, cv, dans_la_file)
        if st.button("Déjà envoyée à la main", width="stretch", key=f"a-la-main-{cle}"):
            envoyee_a_la_main(d, destinataire, dans_la_file)
    else:
        with st.expander("Copier l'email"):
            st.code(f"Objet : {objet}\n\n{texte}", language=None, wrap_lines=True)
        if st.button("Je l'ai envoyée", type="primary", icon=":material/check:", width="stretch", key=f"a-la-main-{cle}"):
            envoyee_a_la_main(d, destinataire, dans_la_file)
        st.caption("Envoi en un clic par Outlook : ajoute `OUTLOOK_ADRESSE` dans `.env`.")


def actions_site(d: dict, dans_la_file: bool) -> None:
    email, cle = d["email"], str(d["email"]["id"])
    st.markdown("**1. Postuler sur leur site**")
    liens = [(f"Offre : {o['titre']}", o["url"]) for o in json.loads(email["offres_alternance"] or "[]")[:2]]
    if email["page_carrieres"]:
        liens.append(("Page carrières", email["page_carrieres"]))
    elif email["site_web"]:
        liens.append(("Site de l'entreprise", email["site_web"]))
    for rang, (libelle, url) in enumerate(liens):
        st.link_button(libelle, url, icon=":material/open_in_new:", width="stretch",
                       type="primary" if rang == 0 else "secondary")
    st.markdown("**2. Pièces à joindre**")
    cv = cv_a_joindre(d["entreprise"])
    if cv:
        st.download_button(f"CV {'adapté' if cv[2] else '(pas de CV adapté)'}", cv[0].read_bytes(), file_name=cv[1],
                           mime="application/pdf", icon=":material/download:", width="stretch",
                           key=f"cv-site-{cle}", on_click="ignore")
    lettre_du_site(d)
    st.markdown("**3. C'est fait**")
    if st.button("J'ai postulé sur leur site", type="primary", icon=":material/check:", width="stretch",
                 key=f"postule-site-{cle}"):
        enregistrer(d, "formulaire", "formulaire du site", "Candidature enregistrée", dans_la_file)


def lettre_du_site(d: dict) -> None:
    """Lettre de motivation, que certains formulaires demandent : téléchargement, ou rédaction à la demande."""
    cible = assistant.PREFIXE_ENTREPRISE + d["entreprise"]["id"]
    with connexion() as c:
        versions = stockage.lettres_adaptees(c, cible)
    if versions and Path(versions[0]["chemin_pdf"]).exists():
        nom = lettre.nom_fichier(cible, d["entreprise"]["nom"])
        st.download_button("Lettre de motivation", Path(versions[0]["chemin_pdf"]).read_bytes(), file_name=nom,
                           mime="application/pdf", icon=":material/download:", width="stretch",
                           key=f"lettre-site-{cible}", on_click="ignore")
    elif st.button("Rédiger une lettre de motivation", icon=":material/edit_document:", width="stretch",
                   key=f"rediger-lettre-{cible}", help="Seulement si le formulaire en demande une · ≈ 30 s (quota Claude)"):
        generer_lettre(cible)


def actions_contact(d: dict, dans_la_file: bool) -> None:
    email, cle = d["email"], str(d["email"]["id"])
    st.markdown("Ni adresse ni page carrières trouvée. Cherche une adresse avec l'outil **Contacts** ci-dessous, "
                "ou écris sur LinkedIn :")
    for libelle, url in contacts.liens_linkedin(d["entreprise"]["nom"], []):
        st.link_button(libelle, url, icon=":material/open_in_new:", width="stretch")
    if email["note_linkedin"]:
        st.code(email["note_linkedin"], language=None, wrap_lines=True)
    personne = st.text_input("Personne contactée sur LinkedIn", key=f"personne-{cle}")
    if st.button("Invitation envoyée", type="primary", icon=":material/check:", width="stretch", key=f"linkedin-{cle}"):
        if personne.strip():
            enregistrer(d, "linkedin", personne.strip(), "Invitation enregistrée", dans_la_file)
        else:
            st.error("Indique la personne contactée.")


def autres_canaux(d: dict, dans_la_file: bool) -> None:
    """Candidature envoyée ailleurs (formulaire, LinkedIn…) : enregistrée pour que les relances suivent."""
    entreprise = d["entreprise"]
    with st.popover("Postulé autrement", icon=":material/more_horiz:", type="tertiary"):
        choix = st.radio("Comment as-tu postulé ?", list(CANAUX_HORS_APP), key=f"canal-{entreprise['id']}")
        if st.button("Enregistrer la candidature", key=f"hors-app-{entreprise['id']}", type="primary"):
            canal, destinataire = CANAUX_HORS_APP[choix]
            enregistrer(d, canal, destinataire, "Candidature enregistrée", dans_la_file)


# ---------------------------------------------------------------- Outils (affichés à la demande)

def outils(d: dict) -> None:
    """Outils secondaires, rendus seulement quand on les ouvre : aucun appel réseau pour rien."""
    entreprise = d["entreprise"]
    disponibles = OUTILS if d["email"] else ["Contacts", "LinkedIn"]
    defaut = "Contacts" if d["email"] and d["canal"] == "contact" else None
    choix = st.segmented_control("Outils", disponibles, default=defaut, key=f"outil-{entreprise['id']}",
                                 label_visibility="collapsed")
    if choix is None:
        return
    with st.container(border=True):
        {"Contacts": outil_contacts, "LinkedIn": outil_linkedin, "Lettre": outil_lettre,
         "CV adapté": outil_cv, "Refaire": outil_refaire}[choix](d)


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def dirigeants_en_cache(siret: str | None) -> list[dict]:
    try:
        return contacts.dirigeants(siret)
    except Exception:
        return []


@st.cache_data(ttl=600, show_spinner=False)
def quota_hunter() -> dict | None:
    try:
        return hunter.quota()
    except hunter.ErreurHunter:
        return None


@st.cache_data(ttl=600, show_spinner=False)
def quota_prospeo() -> dict | None:
    try:
        return prospeo.quota()
    except prospeo.ErreurProspeo:
        return None


def outil_contacts(d: dict) -> None:
    entreprise, email = d["entreprise"], d["email"]
    personnes = dirigeants_en_cache(entreprise["siret"])
    gauche, droite = st.columns(2, gap="large")
    with gauche:
        st.markdown("**Dirigeants** · registre national des entreprises")
        for personne in personnes:
            st.markdown(f"- {personne['prenoms']} {personne['nom']} — {personne['qualite'] or 'dirigeant'}")
        if not personnes:
            st.caption("Aucun dirigeant personne physique trouvé.")
        st.markdown("**Publiés par l'entreprise** · trouvés par Claude, vérifiés sur la page source")
        if email:
            for publie in json.loads(email["emails_publics"]):
                etat = {True: ":green[vérifiée]", False: ":orange[absente de la page : ne pas utiliser]",
                        None: ":gray[page inaccessible]"}[publie["verifiee"]]
                st.markdown(f"- `{publie['adresse']}` ({publie['usage']}) · {etat} · [source]({publie['source']})")
            liens = [f"[site]({email['site_web']})" if email["site_web"] else "",
                     f"[carrières / contact]({email['page_carrieres']})" if email["page_carrieres"] else "",
                     f"[annuaire](https://annuaire-entreprises.data.gouv.fr/etablissement/{entreprise['siret']})"
                     if entreprise["siret"] else ""]
            st.caption(" · ".join(x for x in liens if x) + (f" · tél. {entreprise['telephone']}" if entreprise["telephone"] else ""))
        else:
            st.caption("Rien tant que Claude n'a pas préparé la candidature.")
    with droite:
        recherche_nominative(d, personnes)


def recommandation(d: dict) -> None:
    """Parmi plusieurs contacts trouvés, celui que Claude recommande (mis en cache)."""
    entreprise, trouvees = d["entreprise"], d["trouvees"]
    with connexion() as c:
        reco = stockage.recommandation_contact(c, entreprise["id"])
    if reco and reco["email"] in {t["email"] for t in trouvees}:
        st.success(f"**Recommandé : {reco['email']}** — {reco['raison']}", icon=":material/recommend:")
        return
    if profil_en_cache() and st.button("Qui contacter en priorité ?", key=f"reco-{entreprise['id']}",
                                       icon=":material/auto_awesome:", help="Claude compare les contacts (quota, effort bas)"):
        with st.spinner("Claude compare les contacts…"):
            try:
                choix = hunter.recommander_contact(trouvees, entreprise["id"])
                with connexion() as c:
                    stockage.enregistrer_recommandation(c, entreprise["id"], choix.email, choix.raison)
                st.rerun()
            except ErreurLLM as erreur:
                st.error(str(erreur))


def recherche_nominative(d: dict, personnes: list[dict]) -> None:
    """Adresse d'une personne par Hunter.io (Prospeo en relais), à la demande : chaque recherche coûte un crédit."""
    entreprise, email, trouvees = d["entreprise"], d["email"], d["trouvees"]
    quota, quota_relais = quota_hunter(), quota_prospeo()
    par_prospeo = quota_relais is not None and (quota is None or quota["recherches"] == 0)
    st.markdown(f"**Adresse nominative** · {'Prospeo' if par_prospeo else 'Hunter.io'}")
    if quota is None and quota_relais is None:
        st.caption("Ajoute `HUNTER_API_KEY` ou `PROSPEO_API_KEY` dans `.env` pour chercher l'adresse d'une personne.")
        return
    fiabilite = {"valid": "valide", "accept_all": "accepte tout (risque de rebond)", "invalid": "invalide",
                 "webmail": "adresse personnelle"}
    if trouvees:
        st.dataframe([{"Adresse": a["email"], "Personne et poste": a["poste"] or "inconnu", "Confiance": a["score"],
                       "Vérification": fiabilite.get(a["statut"], "non vérifiée")} for a in trouvees],
                     hide_index=True, height=min(36 * len(trouvees) + 40, 300), row_height=34,
                     column_config={"Confiance": st.column_config.NumberColumn(format="%d/100", width="small")})
    if len(trouvees) > 1:
        recommandation(d)
    publiees = [p["adresse"] for p in json.loads(email["emails_publics"])] if email else []
    motif = hunter.format_connu(entreprise["id"])
    domaine = st.text_input("Domaine", value=hunter.domaine(email["site_web"] if email else None, publiees) or "",
                            key=f"domaine-{entreprise['id']}", placeholder="exemple.fr")
    if motif and not trouvees:
        st.caption(f"Format des adresses connu : **{hunter.format_lisible(motif)}@{domaine or '…'}**")
    if not domaine:
        return
    noms = {f"{p['prenoms'].split(' ')[0]} {p['nom']}": p for p in personnes}
    choix = st.selectbox("Chercher l'adresse de", list(noms), index=None, key=f"personne-hunter-{entreprise['id']}",
                         placeholder="Un dirigeant" if noms else "Aucun dirigeant connu")
    with st.container(horizontal=True):
        if st.button("Cette personne", key=f"hunter-personne-{entreprise['id']}", disabled=not choix,
                     help=f"1 crédit {'Prospeo' if par_prospeo else 'Hunter'} si une adresse est trouvée"):
            personne = noms[choix]
            chercher = prospeo.trouver_email if par_prospeo else hunter.trouver_email
            with st.spinner(f"Recherche sur {domaine}…"):
                try:
                    if chercher(entreprise["id"], domaine, personne["prenoms"].split(" ")[0], personne["nom"]):
                        quota_hunter.clear()
                        quota_prospeo.clear()
                        st.rerun()
                    st.warning("Aucune adresse trouvée (aucun crédit consommé).")
                except (hunter.ErreurHunter, prospeo.ErreurProspeo) as erreur:
                    st.error(str(erreur))
        if st.button("Tout le domaine", key=f"hunter-domaine-{entreprise['id']}",
                     disabled=not (quota and quota["recherches"]), help="Toutes les adresses connues · 1 crédit Hunter"):
            with st.spinner(f"Recherche sur {domaine}…"):
                try:
                    resultat = hunter.adresses_du_domaine(entreprise["id"], domaine)
                    quota_hunter.clear()
                    st.toast(f"Format des adresses : {hunter.format_lisible(resultat.get('pattern'))}")
                    st.rerun()
                except hunter.ErreurHunter as erreur:
                    st.error(str(erreur))
        if motif and st.button("Déduire", key=f"hunter-deduire-{entreprise['id']}",
                               disabled=not (choix and quota and quota["verifications"]),
                               help=f"Format « {hunter.format_lisible(motif)} » appliqué au nom choisi, puis vérifié "
                                    "(1 vérification, pas de recherche)"):
            personne = noms[choix]
            adresse = hunter.construire_adresse(motif, personne["prenoms"].split(" ")[0], personne["nom"], domaine)
            with st.spinner(f"Vérification de {adresse}…"):
                try:
                    resultat = hunter.verifier_et_retenir(entreprise["id"], adresse, personne["prenoms"], personne["nom"])
                    quota_hunter.clear()
                    if resultat["verification"]["status"] == "invalid":
                        st.error(f"{adresse} : adresse invalide, ne l'utilise pas.")
                    else:
                        st.rerun()
                except hunter.ErreurHunter as erreur:
                    st.error(str(erreur))
    restants = []
    if quota:
        restants.append(f"Hunter : {quota['recherches']} recherches, {quota['verifications']} vérifications")
    if quota_relais:
        restants.append(f"Prospeo : {quota_relais['credits']} crédits")
    st.caption(f"Crédits restants ce mois · {' · '.join(restants)}")


def outil_linkedin(d: dict) -> None:
    entreprise, email = d["entreprise"], d["email"]
    st.caption("Ouvre une recherche, choisis la personne, puis envoie une invitation avec la note.")
    with st.container(horizontal=True):
        for libelle, url in contacts.liens_linkedin(entreprise["nom"], dirigeants_en_cache(entreprise["siret"])):
            st.link_button(libelle, url, icon=":material/open_in_new:")
    if email and email["note_linkedin"]:
        st.code(email["note_linkedin"], language=None, wrap_lines=True)
        st.caption(f"{len(email['note_linkedin'])} / 300 caractères")
        with st.container(horizontal=True, vertical_alignment="bottom"):
            personne = st.text_input("Personne contactée", key=f"personne-outil-{entreprise['id']}", width=320)
            if st.button("Invitation envoyée", key=f"linkedin-outil-{entreprise['id']}"):
                if personne.strip():
                    enregistrer(d, "linkedin", personne.strip(), "Invitation enregistrée", dans_la_file=False)
                else:
                    st.error("Indique la personne contactée.")


def outil_lettre(d: dict) -> None:
    cible = assistant.PREFIXE_ENTREPRISE + d["entreprise"]["id"]
    with connexion() as c:
        versions = stockage.lettres_adaptees(c, cible)
    if st.button("Regénérer la lettre" if versions else "Rédiger la lettre de motivation", key=f"lettre-{cible}",
                 icon=":material/edit_document:", help="≈ 20 à 40 s : rédaction par Claude, mise en page, PDF d'une page"):
        generer_lettre(cible)
    if not versions:
        st.caption("Pour les formulaires qui en demandent une : une page, à partir de la même recherche que l'email.")
        return
    derniere = versions[0]
    st.caption(f"Rédigée le {date_lisible(derniere['date'])}" + (f" · {len(versions)} versions" if len(versions) > 1 else ""))
    if Path(derniere["chemin_pdf"]).exists():
        afficher_lettre(derniere["objet"], json.loads(derniere["paragraphes"]), derniere["chemin_pdf"],
                        lettre.nom_fichier(cible, d["entreprise"]["nom"]))
    else:
        st.warning("Le fichier PDF a été supprimé : regénère-la.")


def outil_cv(d: dict) -> None:
    entreprise = d["entreprise"]
    cible = assistant.PREFIXE_ENTREPRISE + entreprise["id"]
    if not cv_modele.CHEMIN_MODELE.exists():
        st.warning("Il manque le **modèle HTML** de ton CV (page **Profil**).")
        return
    with connexion() as c:
        versions = stockage.cv_adaptes(c, cible)
    if st.button("Regénérer le CV" if versions else "Adapter mon CV à cette entreprise", key=f"cv-{entreprise['id']}",
                 icon=":material/auto_awesome:", help="≈ 1 min : Claude réécrit les textes, la mise en page est vérifiée"):
        with st.status("Adaptation du CV…", expanded=True) as statut:
            try:
                cv_adapte.adapter(cible, progression=st.write)
                statut.update(label="CV adapté prêt", state="complete")
                st.rerun()
            except (ErreurLLM, cv_modele.ErreurModele) as erreur:
                statut.update(label="Échec", state="error")
                st.error(str(erreur))
    if not versions:
        return
    derniere = versions[0]
    st.caption(f"Généré le {date_lisible(derniere['date'])}" + (f" · {len(versions)} versions" if len(versions) > 1 else ""))
    if Path(derniere["chemin_pdf"]).exists():
        afficher_cv_adapte({"changements": json.loads(derniere["changements"]), "alertes": json.loads(derniere["alertes"]),
                            "conseil": derniere["conseil"]}, derniere["chemin_pdf"], cv_adapte.nom_fichier(cible, entreprise["nom"]))
    else:
        st.warning("Le fichier PDF a été supprimé : regénère-le.")


def outil_refaire(d: dict) -> None:
    st.markdown("Refaire la recherche sur l'entreprise et réécrire l'email, par exemple si Claude s'est trompé "
                "d'entreprise. Le CV adapté n'est pas touché.")
    if d["versions"] > 1:
        st.caption(f"{d['versions']} versions déjà rédigées · dernière le {date_lisible(d['email']['date'])}")
    if st.button("Refaire la recherche et l'email", key=f"refaire-{d['entreprise']['id']}", icon=":material/refresh:",
                 help="≈ 1 à 2 min, recherche web (utilise le quota)"):
        with st.spinner("Claude se renseigne sur l'entreprise, relève ses contacts publiés et rédige…"):
            try:
                with connexion() as c:
                    candidature.rediger_email(c, d["entreprise"])
                st.rerun()
            except ErreurLLM as erreur:
                st.error(str(erreur))


# ---------------------------------------------------------------- Page « Entreprises »

EFFECTIFS = {"Tous les effectifs": 0, "10 salariés et plus": 10, "50 salariés et plus": 50, "250 salariés et plus": 250}
VUES = {
    "À contacter": lambda e: not e["nb_candidatures"] and e["preparation"] != "écartée",
    "Prêtes": preparation.a_envoyer,
    "Contactées": lambda e: bool(e["nb_candidatures"]),
    "Écartées": lambda e: e["preparation"] == "écartée",
    "Toutes": lambda e: True,
}
# Streamlit efface l'état d'un widget non affiché : on le réaffecte à chaque exécution pour retrouver les filtres
# intacts en revenant d'une fiche
FILTRES = {"f_effectif": "50 salariés et plus", "f_villes": [], "f_distance": collecte.RAYON_KM,
           "f_vue": "À contacter", "f_recherche": ""}


def etat(entreprise) -> str:
    if entreprise["nb_candidatures"]:
        return "Envoyée"
    if entreprise["preparation"] == "écartée":
        return "Écartée"
    if entreprise["preparation"] == "en cours":
        return "En préparation"
    if entreprise["preparation"] == "en attente":
        return "En file"
    if entreprise["nb_emails"]:
        return "Prête"
    return "Échec" if entreprise["preparation"] == "échec" else ""


def preparable(entreprise) -> bool:
    return (not entreprise["nb_emails"] and not entreprise["nb_candidatures"]
            and entreprise["preparation"] not in ("en attente", "en cours"))


def page_entreprises() -> None:
    for cle, defaut in FILTRES.items():
        st.session_state[cle] = st.session_state.get(cle, defaut)
    if entreprise_id := st.session_state.get("fiche"):
        fiche(entreprise_id)
        return

    entete("Entreprises", "Entreprises du numérique à 30 km ou moins (La bonne alternance et annuaire officiel, "
                          "écoles et CFA exclus). Sélectionne celles que Claude doit préparer.")
    with connexion() as c:
        toutes = stockage.lister_entreprises(c)
    if not toutes:
        st.info("Aucune entreprise : lance une collecte (page **Profil**, onglet Automatisation).")
        return

    etat_session = st.session_state
    villes = sorted({e["ville"] for e in toutes if e["ville"]})
    etat_session.f_villes = [v for v in etat_session.f_villes if v in villes]
    ligne = st.columns([3, 2, 3, 2], vertical_alignment="bottom")
    ligne[0].text_input("Rechercher", key="f_recherche", placeholder="Nom de l'entreprise", icon=":material/search:")
    ligne[1].selectbox("Effectif", list(EFFECTIFS), key="f_effectif")
    ligne[2].multiselect("Villes", villes, key="f_villes", format_func=str.title, placeholder="Toutes les villes")
    ligne[3].slider("Distance maximale", 1, collecte.RAYON_KM, key="f_distance", format="%d km")

    recherche = etat_session.f_recherche.lower().strip()
    retenues = [e for e in toutes
                if (preparation.effectif_minimum(e["taille"]) or 0) >= EFFECTIFS[etat_session.f_effectif]
                and (not etat_session.f_villes or e["ville"] in etat_session.f_villes)
                and e["distance_km"] <= etat_session.f_distance and recherche in e["nom"].lower()]
    comptes = {vue: sum(map(filtre, retenues)) for vue, filtre in VUES.items()}
    st.segmented_control("Afficher", list(VUES), key="f_vue", required=True, label_visibility="collapsed",
                         format_func=lambda v: f"{v} ({comptes[v]})")
    liste = [e for e in retenues if VUES[etat_session.f_vue](e)]
    barre = st.container()
    if not liste:
        st.info("Aucune entreprise avec ces filtres.")
        return
    evenement = st.dataframe(
        [{"État": etat(e), "Entreprise": e["nom"], "Ville": (e["ville"] or "").title(), "Distance": e["distance_km"],
          "Effectif": libelle_effectif(e["taille"]), "Catégorie": e["categorie"] or "", "Secteur": e["secteur"] or ""}
         for e in liste],
        key=f"table-{etat_session.get('version_tableau', 0)}", on_select="rerun", selection_mode="multi-row",
        hide_index=True, row_height=38, height=560,
        column_config={"État": st.column_config.TextColumn(width="small"),
                       "Entreprise": st.column_config.TextColumn(width="large"),
                       "Distance": st.column_config.NumberColumn(format="%.1f km", width="small"),
                       "Catégorie": st.column_config.TextColumn(width="small")})
    choisies = [liste[i] for i in evenement.selection.rows]
    with barre, st.container(horizontal=True, vertical_alignment="center"):
        if choisies:
            preparables = [e["id"] for e in choisies if preparable(e)]
            st.markdown(f"**{pluriel(len(choisies), 'sélectionnée')}**")
            st.button(f"Préparer avec Claude ({len(preparables)})", type="primary", icon=":material/auto_awesome:",
                      disabled=not preparables or not profil_en_cache(), on_click=mettre_en_preparation,
                      args=(preparables,), help="Recherche, email et CV adapté, en arrière-plan (≈ 1 min 30 chacune)")
            if len(choisies) == 1:
                st.button("Ouvrir la fiche", icon=":material/open_in_full:", on_click=ouvrir_fiche,
                          args=(choisies[0]["id"],))
            st.button("Pas pour moi", icon=":material/block:", type="tertiary", on_click=ecarter_la_selection,
                      args=([e["id"] for e in choisies],))
        else:
            st.caption(f"{pluriel(len(liste), 'entreprise')} · coche des lignes pour les faire préparer par Claude, "
                       "ou une seule pour ouvrir sa fiche")
            libres = [e["id"] for e in liste if preparable(e)][:10]
            if libres and profil_en_cache():
                st.space("stretch")
                st.button(f"Préparer les {len(libres)} premières", icon=":material/auto_awesome:",
                          on_click=mettre_en_preparation, args=(libres,),
                          help="Entreprises jamais préparées, dans l'ordre affiché (≈ 1 min 30 chacune, en arrière-plan)")


def ouvrir_fiche(entreprise_id: str) -> None:
    st.session_state.fiche = entreprise_id


def ecarter_la_selection(entreprise_ids: list[str]) -> None:
    ecarter(entreprise_ids)
    st.session_state.version_tableau = st.session_state.get("version_tableau", 0) + 1


def fiche(entreprise_id: str) -> None:
    st.button("Retour à la liste", icon=":material/arrow_back:", type="tertiary",
              on_click=lambda: st.session_state.pop("fiche", None))
    with connexion() as c:
        entreprise = next((e for e in stockage.lister_entreprises(c) if e["id"] == entreprise_id), None)
        d = dossier(c, entreprise) if entreprise else None
    if d is None:
        st.session_state.pop("fiche", None)
        st.rerun()
    carte(d, dans_la_file=False)
