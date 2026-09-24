"""Envoi des candidatures et des relances par Outlook, avec le compte de l'université (Microsoft 365).

Microsoft 365 n'accepte plus l'envoi par mot de passe (SMTP) : l'application pilote donc Outlook, déjà installé
et connecté au compte (automatisation COM). Aucun mot de passe n'est stocké, les messages apparaissent dans
« Éléments envoyés » et les réponses arrivent dans Outlook comme d'habitude.
Chaque envoi est déclenché par un clic : rien ne part tout seul.
"""

import os
import shutil
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import pythoncom
import win32com.client
import winerror

DOSSIER_ENVOYES = 5  # olFolderSentMail
DOSSIER_BOITE_ENVOI = 4  # olFolderOutbox
ELEMENTS_PARCOURUS = 300  # messages envoyés examinés pour retrouver celui qu'on relance
ATTENTE_ENVOI_S = 30
PR_SMTP_ADDRESS = "http://schemas.microsoft.com/mapi/proptag/0x39FE001E"
# Outlook lancé par l'application se ferme dès qu'on le lâche : un envoi qui tombe pendant sa fermeture reçoit
# l'une de ces erreurs (« le serveur RPC n'est pas disponible »…). On attend qu'il ait fini, puis on en relance un
OUTLOOK_DECROCHE = {
    winerror.HRESULT_FROM_WIN32(winerror.RPC_S_SERVER_UNAVAILABLE),
    winerror.HRESULT_FROM_WIN32(winerror.RPC_S_CALL_FAILED),
    winerror.RPC_E_DISCONNECTED,
    winerror.CO_E_SERVER_EXEC_FAILURE,
}
ESSAIS = 3
ATTENTE_FERMETURE_S = 5


class ErreurEnvoi(RuntimeError):
    pass


def configure() -> bool:
    return bool(os.environ.get("OUTLOOK_ADRESSE"))


def _outlook():
    """(application Outlook, compte d'envoi). Démarre Outlook en arrière-plan s'il est fermé."""
    pythoncom.CoInitialize()  # Streamlit exécute chaque page dans un fil différent
    try:
        outlook = win32com.client.Dispatch("Outlook.Application")
    except pythoncom.com_error as erreur:
        if erreur.hresult in OUTLOOK_DECROCHE:
            raise  # il était en train de se fermer : envoyer() réessaie
        raise ErreurEnvoi("Impossible d'ouvrir Outlook : il doit être installé (version classique).") from erreur
    adresse = os.environ["OUTLOOK_ADRESSE"].lower()
    for compte in outlook.Session.Accounts:
        if compte.SmtpAddress.lower() == adresse:
            return outlook, compte
    raise ErreurEnvoi(f"Le compte {adresse} n'est pas configuré dans Outlook.")


def tester_connexion() -> None:
    _outlook()


@contextmanager
def outlook_ouvert():
    """Garde Outlook ouvert le temps d'une série d'envois, au lieu qu'il se ferme et se relance entre deux emails."""
    try:
        outlook, _ = _outlook()
    except (ErreurEnvoi, pythoncom.com_error):
        outlook = None  # chaque envoi dira lui-même ce qui ne va pas
    try:
        yield
    finally:
        del outlook


def _attendre_depart(outlook) -> None:
    """Outlook lancé par l'application peut se refermer avant d'avoir envoyé : on force l'envoi et on attend."""
    boite_envoi = outlook.Session.GetDefaultFolder(DOSSIER_BOITE_ENVOI)
    outlook.Session.SendAndReceive(False)
    fin = time.monotonic() + ATTENTE_ENVOI_S
    while boite_envoi.Items.Count and time.monotonic() < fin:
        time.sleep(1)
    if boite_envoi.Items.Count:
        raise ErreurEnvoi("Le message attend dans la boîte d'envoi d'Outlook : ouvre Outlook pour qu'il parte.")


def _adresse(destinataire_outlook) -> str:
    """Adresse SMTP d'un destinataire : pour un compte Microsoft 365, Address est un identifiant interne (X500)."""
    try:
        return destinataire_outlook.PropertyAccessor.GetProperty(PR_SMTP_ADDRESS).lower()
    except pythoncom.com_error:
        return (destinataire_outlook.Address or "").lower()


def _envoye_a(message, destinataire: str) -> bool:
    return any(_adresse(r) == destinataire.lower() for r in message.Recipients)


def _dernier_envoi_a(outlook, destinataire: str):
    """Dernier message envoyé à cette adresse (candidature ou relance précédente), None si introuvable."""
    elements = outlook.Session.GetDefaultFolder(DOSSIER_ENVOYES).Items
    elements.Sort("[SentOn]", True)
    for numero, element in enumerate(elements):
        if numero >= ELEMENTS_PARCOURUS:
            break
        if _envoye_a(element, destinataire):
            return element
    return None


def _preparer(destinataire: str, objet: str, texte: str, piece_jointe: Path | None, relance: bool):
    """(application Outlook, message prêt à partir)."""
    outlook, compte = _outlook()
    original = _dernier_envoi_a(outlook, destinataire) if relance else None
    if original is not None:
        message = original.ReplyAll()
        message.Body = f"{texte}\n\n{message.Body}"
        if not _envoye_a(message, destinataire):
            message.Recipients.Add(destinataire)
            message.Recipients.ResolveAll()
    else:
        message = outlook.CreateItem(0)  # olMailItem
        message.To = destinataire
        message.Subject = objet
        message.Body = texte
    # SendUsingAccount ne s'affecte pas directement avec pywin32 : appel par son identifiant (64209)
    message._oleobj_.Invoke(64209, 0, 8, 0, compte)
    if piece_jointe:
        message.Attachments.Add(str(piece_jointe))
    return outlook, message


def envoyer(destinataire: str, objet: str, texte: str, piece_jointe: Path | None = None,
            nom_piece: str | None = None, relance: bool = False) -> None:
    """Envoie l'email. Relance : réponse au dernier message envoyé à ce destinataire, pour rester dans le même fil
    (l'ancien message est cité en dessous) ; à défaut, nouvel email avec l'objet donné."""
    with tempfile.TemporaryDirectory() as dossier:
        if piece_jointe:  # copie sous le nom voulu : c'est le nom du fichier que verra le recruteur
            copie = Path(dossier) / (nom_piece or piece_jointe.name)
            shutil.copyfile(piece_jointe, copie)
            piece_jointe = copie
        # On ne réessaie que tant que rien n'est parti : jamais après Send(), pour ne pas envoyer deux fois
        for essai in range(1, ESSAIS + 1):
            try:
                outlook, message = _preparer(destinataire, objet, texte, piece_jointe, relance)
                break
            except pythoncom.com_error as erreur:
                if erreur.hresult not in OUTLOOK_DECROCHE or essai == ESSAIS:
                    raise ErreurEnvoi(f"Outlook n'a pas pu préparer l'email, rien n'est parti : {erreur}") from erreur
                time.sleep(ATTENTE_FERMETURE_S)
        try:
            message.Send()
        except pythoncom.com_error as erreur:
            raise ErreurEnvoi(f"Outlook a refusé l'envoi : {erreur}") from erreur
    try:
        _attendre_depart(outlook)
    except pythoncom.com_error as erreur:
        raise ErreurEnvoi("Outlook s'est fermé juste après l'envoi : vérifie « Éléments envoyés » avant de "
                          "renvoyer, le message est peut-être parti.") from erreur
