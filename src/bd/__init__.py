"""Base de données SQLite : tout le SQL du projet est dans ce paquet.

S'utilise d'un bloc, sans connaître le fichier où chaque fonction est rangée :

    from contextlib import closing
    from src import bd

    with closing(bd.connecter()) as c:
        entreprises = bd.lister_entreprises(c)

Ce fichier sert aussi de sommaire : une fonction ajoutée dans un module doit être ajoutée ici pour être visible.
Les tables sont décrites dans schema.sql.
"""

from src.bd.connexion import CHEMIN_BASE, connecter, enregistrer, inserer, maintenant
from src.bd.documents import (
    analyse_offre,
    competences_declarees,
    cv_adaptes,
    declarer_competence,
    enregistrer_analyse,
    lettres_adaptees,
    tous_cv_adaptes,
)
from src.bd.entreprises import (
    changer_preparation,
    chercher_entreprises,
    demander_preparations,
    ecarter_entreprises,
    email_par_id,
    emails_entreprise,
    enregistrer_email,
    enregistrer_hunter,
    enregistrer_recommandation,
    entreprise_par_id,
    entreprises_recherchees,
    etat_preparations,
    hunter_en_cache,
    hunter_par_entreprise,
    lister_entreprises,
    preparations_du_jour,
    prochaine_preparation,
    recommandation_contact,
    reprendre_preparations_interrompues,
    retablir_entreprise,
    statut_preparation,
)
from src.bd.executions import derniere_execution, enregistrer_execution
from src.bd.offres import (
    AGE_MAX_JOURS,
    classement,
    derniere_collecte,
    derniere_notation,
    enregistrer_notations,
    enregistrer_offre_externe,
    filtre_age,
    nombre_offres_actives,
    nouvelles_offres_visibles,
    offre_externe,
    offre_par_id,
    offres_a_noter,
    offres_actives,
    offres_exclues,
    offres_externes,
)
from src.bd.suivi import (
    DELAI_RELANCE_JOURS,
    MAX_RELANCES,
    STATUTS_EN_COURS,
    candidature_par_id,
    candidatures,
    candidatures_a_relancer,
    changer_statut,
    enregistrer_candidature,
    marquer_relance_envoyee,
    relance_en_attente,
)
