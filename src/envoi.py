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
from pathlib import Path

import pythoncom
import win32com.client

DOSSIER_ENVOYES = 5  # olFolderSentMail
DOSSIER_BOITE_ENVOI = 4  # olFolderOutbox
ELEMENTS_PARCOURUS = 300  # messages envoyés examinés pour retrouver celui qu'on relance
ATTENTE_ENVOI_S = 30
PR_SMTP_ADDRESS = "http://schemas.microsoft.com/mapi/proptag/0x39FE001E"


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
        raise ErreurEnvoi("Impossible d'ouvrir Outlook : il doit être installé (version classique).") from erreur
    adresse = os.environ["OUTLOOK_ADRESSE"].lower()
    for compte in outlook.Session.Accounts:
        if compte.SmtpAddress.lower() == adresse:
            return outlook, compte
    raise ErreurEnvoi(f"Le compte {adresse} n'est pas configuré dans Outlook.")


def tester_connexion() -> None:
    _outlook()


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


def envoyer(destinataire: str, objet: str, texte: str, piece_jointe: Path | None = None,
            nom_piece: str | None = None, relance: bool = False) -> None:
    """Envoie l'email. Relance : réponse au dernier message envoyé à ce destinataire, pour rester dans le même fil
    (l'ancien message est cité en dessous) ; à défaut, nouvel email avec l'objet donné."""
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

    with tempfile.TemporaryDirectory() as dossier:
        if piece_jointe:  # copie sous le nom voulu : c'est le nom du fichier que verra le recruteur
            copie = Path(dossier) / (nom_piece or piece_jointe.name)
            shutil.copyfile(piece_jointe, copie)
            message.Attachments.Add(str(copie))
        try:
            message.Send()
        except pythoncom.com_error as erreur:
            raise ErreurEnvoi(f"Outlook a refusé l'envoi : {erreur}") from erreur
    _attendre_depart(outlook)
