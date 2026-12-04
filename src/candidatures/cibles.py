"""Cible d'une candidature : offre collectée, offre collée par l'utilisateur, ou entreprise (candidature spontanée).

L'identifiant d'une cible dit sa nature (préfixes ci-dessous). contexte_cible() la décrit en texte pour les prompts :
CV adapté, lettre, compétences à confirmer, choix du contact, assistant d'entretien.
"""

import json
from contextlib import closing

from src import bd

PREFIXE_EXTERNE = "ext-"        # offre collée par l'utilisateur plutôt que collectée via l'API
PREFIXE_ENTREPRISE = "ent-"     # candidature spontanée : la cible est une entreprise, sans offre


def fiche_entreprise(entreprise_id: str) -> str:
    """Tout ce que l'application sait d'une entreprise, pour une candidature spontanée."""
    with closing(bd.connecter()) as c:
        entreprise = c.execute("SELECT * FROM entreprises WHERE id = ?", (entreprise_id,)).fetchone()
        if entreprise is None:
            return f"Aucune entreprise avec l'id {entreprise_id}."
        emails = bd.emails_entreprise(c, entreprise_id)
        offres = c.execute("SELECT titre, description FROM offres WHERE entreprise LIKE ? AND exclusion IS NULL",
                           (f"%{entreprise['nom']}%",)).fetchall()
    texte = (f"Candidature spontanée : aucune offre publiée.\n"
             f"Entreprise : {entreprise['nom']}\nSecteur : {entreprise['secteur']}\n"
             f"Effectif : {entreprise['taille']}\nAdresse : {entreprise['adresse']} ({entreprise['distance_km']} km)")
    if emails:
        recherche = emails[0]
        texte += (f"\n\nCe que fait l'entreprise (recherche web) : {recherche['ce_que_fait']}"
                  f"\nSite : {recherche['site_web'] or '-'} | Page carrières : {recherche['page_carrieres'] or '-'}"
                  f"\nSources consultées : {', '.join(json.loads(recherche['sources']))}")
    for offre in offres[:2]:
        texte += (f"\n\nOffre publiée par cette entreprise : {offre['titre']}\n"
                  f"{offre['description'][:1500]}")
    return texte


def contexte_cible(cible_id: str) -> str:
    """Texte décrivant la cible d'une candidature : offre collectée, offre collée ou entreprise."""
    if cible_id.startswith(PREFIXE_ENTREPRISE):
        return fiche_entreprise(cible_id.removeprefix(PREFIXE_ENTREPRISE))
    return detail_offre(cible_id)


def detail_offre(offre_id: str) -> str:
    if offre_id.startswith(PREFIXE_EXTERNE):
        with closing(bd.connecter()) as c:
            offre = bd.offre_externe(c, offre_id)
        if offre is None:
            return f"Aucune offre collée avec l'id {offre_id}."
        return (f"Titre : {offre['titre']}\nEntreprise : {offre['entreprise'] or 'non communiquée'}\n"
                f"Lien : {offre['lien'] or '-'}\nOffre copiée par le candidat :\n\n{offre['texte']}")
    with closing(bd.connecter()) as c:
        offre = c.execute("SELECT * FROM offres WHERE id = ?", (offre_id,)).fetchone()
        notation = c.execute("SELECT * FROM notations WHERE offre_id = ? ORDER BY date DESC LIMIT 1", (offre_id,)).fetchone()
    if offre is None:
        return f"Aucune offre avec l'id {offre_id} (utilise chercher_offres pour trouver l'id)."
    texte = (
        f"Titre : {offre['titre']}\nEntreprise : {offre['entreprise'] or 'non communiquée'}\n"
        f"Présentation de l'entreprise : {offre['description_entreprise'] or '-'}\n"
        f"Lieu : {offre['adresse']} ({offre['distance_km']} km)\nNiveau visé : {offre['niveau_diplome']}\n"
        f"Contrat : {', '.join(json.loads(offre['types_contrat']))}, {offre['duree_mois'] or '?'} mois, "
        f"télétravail : {offre['teletravail'] or 'non précisé'}\nLien : {offre['url_candidature']}\n\n"
        f"Description :\n{offre['description']}"
    )
    if notation:
        texte += (
            f"\n\nAnalyse de l'adéquation (score {notation['score']}/100) : {notation['justification']}\n"
            f"Points forts : {'; '.join(json.loads(notation['points_forts']))}\n"
            f"Points de vigilance : {'; '.join(json.loads(notation['points_vigilance']))}"
        )
    return texte
