"""Préparation automatique des candidatures spontanées : recherche web, email et CV adapté, entreprise par entreprise.

Les entreprises sont mises en file (table preparations) depuis l'application ou par la tâche du matin ;
un processus en arrière-plan les traite une à une pendant que l'utilisateur fait autre chose.
Un verrou garantit qu'un seul processus travaille à la fois.
    .venv\\Scripts\\pythonw.exe -m src.candidatures.preparation
"""

import logging
import msvcrt
import subprocess
import sys
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from dotenv import load_dotenv

from src import bd
from src.candidat.profil import profil_en_cache
from src.candidatures import candidature
from src.candidatures.cibles import PREFIXE_ENTREPRISE
from src.config import CHEMIN_ENV, DOSSIER_DATA, RACINE
from src.documents import cv_adapte, cv_modele
from src.ia.llm_client import ErreurLLM, limite_atteinte

CHEMIN_VERROU = DOSSIER_DATA / "preparation.lock"
CHEMIN_JOURNAL = DOSSIER_DATA / "logs" / "preparation.log"
EFFECTIF_MIN_AUTO = 50  # sélection automatique : entreprises de 50 salariés et plus
# Stock visé de candidatures prêtes à envoyer : Claude ne prépare que ce qui manque, donc rien n'est préparé pour
# rien si je n'envoie pas, et le stock se reconstitue au fil des envois
STOCK_CIBLE = 10
PREPARATIONS_MAX_JOUR = 20  # garde-fou du quota Claude (≈ 1 min 30 de travail de Claude par préparation)
journal = logging.getLogger("preparation")


def a_envoyer(entreprise) -> bool:
    """Préparée (email rédigé), ni contactée, ni écartée, ni en cours de préparation : la file « À envoyer »."""
    return (bool(entreprise["nb_emails"]) and not entreprise["nb_candidatures"]
            and entreprise["preparation"] not in ("en attente", "en cours", "écartée"))


def completer_stock(connexion) -> list[str]:
    """Met en file de quoi revenir à STOCK_CIBLE candidatures prêtes (préparations en cours comprises), dans la
    limite de PREPARATIONS_MAX_JOUR par jour. Renvoie les entreprises mises en file."""
    entreprises = bd.lister_entreprises(connexion)
    en_stock = sum(a_envoyer(e) or e["preparation"] in ("en attente", "en cours") for e in entreprises)
    manque = min(STOCK_CIBLE - en_stock, PREPARATIONS_MAX_JOUR - bd.preparations_du_jour(connexion))
    if manque <= 0:
        return []
    entreprise_ids = selection_automatique(connexion, manque)
    bd.demander_preparations(connexion, entreprise_ids)
    return entreprise_ids


def preparer(entreprise_id: str, progression: Callable[[str], None]) -> None:
    """Fait les étapes manquantes : recherche + email, puis CV adapté (si le modèle HTML du CV existe)."""
    with closing(bd.connecter()) as c:
        entreprise = bd.entreprise_par_id(c, entreprise_id)
        if not bd.emails_entreprise(c, entreprise_id):
            progression(f"{entreprise['nom']} : recherche web et rédaction de l'email…")
            candidature.rediger_email(c, entreprise)
        deja_cv = bd.cv_adaptes(c, PREFIXE_ENTREPRISE + entreprise_id)
    if not deja_cv and cv_modele.CHEMIN_MODELE.exists():
        progression(f"{entreprise['nom']} : adaptation du CV…")
        cv_adapte.adapter(PREFIXE_ENTREPRISE + entreprise_id, progression=lambda message: None)


def preparer_avec_reessai(entreprise_id: str, progression: Callable[[str], None]) -> None:
    """Une réponse ratée de Claude (sortie mal formée…) est souvent passagère : un second essai reprend à l'étape qui
    a échoué (celles déjà faites sont sautées). Une limite de l'abonnement, elle, remonte tout de suite."""
    try:
        preparer(entreprise_id, progression)
    except ErreurLLM as probleme:
        if limite_atteinte(probleme):
            raise
        progression(f"Nouvel essai après une réponse ratée : {probleme}")
        preparer(entreprise_id, progression)


def _verrouiller():
    """Fichier verrouillé tant que le processus vit (le système le libère même en cas d'arrêt brutal) ; None si pris."""
    CHEMIN_VERROU.parent.mkdir(parents=True, exist_ok=True)
    fichier = open(CHEMIN_VERROU, "a+")
    fichier.seek(0)  # tous les processus verrouillent le même octet
    try:
        msvcrt.locking(fichier.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        fichier.close()
        return None
    return fichier


def traiter(limite: int | None = None, progression: Callable[[str], None] = print) -> int | None:
    """Traite la file jusqu'à ce qu'elle soit vide (ou `limite` entreprises). Renvoie le nombre d'entreprises
    préparées, ou None si un autre processus s'en occupe déjà.

    Limite Claude atteinte : l'entreprise est remise en file et on s'arrête (reprise au prochain lancement).
    Toute autre erreur (réponse ratée deux fois de suite…) : l'entreprise passe en échec et la file continue.
    """
    verrou = _verrouiller()
    if verrou is None:
        return None
    preparees = 0
    try:
        with closing(bd.connecter()) as c:
            bd.reprendre_preparations_interrompues(c)
        while limite is None or preparees < limite:
            with closing(bd.connecter()) as c:
                entreprise_id = bd.prochaine_preparation(c)
                if entreprise_id is None:
                    break
                bd.changer_preparation(c, entreprise_id, "en cours")
            try:
                preparer_avec_reessai(entreprise_id, progression)
                statut, erreur = "prête", None
                preparees += 1
            except ErreurLLM as probleme:
                if limite_atteinte(probleme):
                    with closing(bd.connecter()) as c:
                        bd.changer_preparation(c, entreprise_id, "en attente", f"Reportée : {probleme}")
                    progression(f"Limite Claude atteinte, reprise plus tard : {probleme}")
                    break
                statut, erreur = "échec", f"Claude : {probleme}"
                journal.warning("Échec de la préparation de %s : %s", entreprise_id, probleme)
            except Exception as probleme:  # une entreprise en échec ne bloque pas les suivantes
                statut, erreur = "échec", f"{type(probleme).__name__} : {probleme}"
                journal.exception("Échec de la préparation de %s", entreprise_id)
            with closing(bd.connecter()) as c:
                bd.changer_preparation(c, entreprise_id, statut, erreur)
    finally:
        verrou.close()
    return preparees


def selection_automatique(connexion, nombre: int) -> list[str]:
    """Les `nombre` entreprises de 50 salariés et plus les plus proches, jamais contactées, préparées ni écartées.

    PME et ETI d'abord : une candidature spontanée a plus de chances d'être lue que chez une grande entreprise
    (GE), où elle atterrit rarement sur le bureau de qui décide. Les GE ne sont pas exclues pour autant, seulement
    reléguées après les PME/ETI à portée.
    """
    eligibles = [e for e in bd.lister_entreprises(connexion)
                if not e["nb_emails"] and not e["nb_candidatures"] and not e["preparation"]
                and (effectif_minimum(e["taille"]) or 0) >= EFFECTIF_MIN_AUTO]
    eligibles.sort(key=lambda e: (e["categorie"] == "GE", e["distance_km"]))
    return [e["id"] for e in eligibles[:nombre]]


def effectif_minimum(taille: str | None) -> int | None:
    """« 50-99 » → 50, « 10000+ » → 10000, inconnu → None."""
    chiffres = (taille or "").split("-")[0].rstrip("+")
    return int(chiffres) if chiffres.isdigit() else None


def lancer_en_arriere_plan() -> None:
    """Démarre un processus de préparation, sans fenêtre et indépendant de l'application (fermer Streamlit ne
    l'interrompt pas) ; il s'arrête aussitôt si un autre travaille déjà."""
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(pythonw if pythonw.exists() else sys.executable), "-m", "src.candidatures.preparation"],
                     cwd=RACINE,
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)


def main() -> None:
    CHEMIN_JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=CHEMIN_JOURNAL, encoding="utf-8", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    load_dotenv(CHEMIN_ENV)
    if not profil_en_cache():
        journal.warning("Aucun profil : importe ton CV (page Profil) avant de préparer des candidatures")
        return
    preparees = traiter(progression=journal.info)
    journal.info("Déjà en cours dans un autre processus" if preparees is None else f"Terminé : {preparees} préparée(s)")


if __name__ == "__main__":
    main()
