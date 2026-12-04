"""Cœur métier d'Alternance Copilot, indépendant de l'interface (Streamlit aujourd'hui, React via api/ demain).

    config.py         chemins partagés (data/, .env, base)
    automatisation.py tâche planifiée du matin : collecte, notation, relances, préparation
    bd/               base SQLite : schéma et requêtes, rangées par table
    ia/               accès à Claude, assistant d'entretien
    candidat/         profil extrait du CV, compétences confirmées
    offres/           collecte des offres et des entreprises, notation
    candidatures/     cible, email, préparation en arrière-plan, envoi, relances
    destinataires/    à qui écrire : contacts publiés, Hunter.io, Prospeo
    documents/        CV adapté et lettre de motivation
"""
