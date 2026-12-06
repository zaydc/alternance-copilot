"""Le profil : le CV importé, ce que Claude en a extrait, et ce qui accompagne les candidatures (compléments,
signature, modèle du CV adapté). Tout reste dans data/, sur ce PC.

N'importe quel CV en PDF convient, pourvu qu'il contienne du texte : Claude en extrait le profil, la page n'affiche
que ce que le CV contient.
"""

from fastapi import APIRouter, HTTPException, UploadFile, status
from pypdf.errors import PyPdfError

from api.routes.redaction import claude_au_travail
from api.schemas import EtatProfil, TexteLibre
from src.candidat import profil as profil_module
from src.candidat.profil import CHEMIN_CV, charger_profil, lire_cv, profil_en_cache
from src.candidatures.candidature import CHEMIN_SIGNATURE
from src.documents import cv_modele
from src.documents.cv_modele import CHEMIN_MODELE

router = APIRouter(tags=["profil"])

TAILLE_MAX = 5 * 1024 * 1024  # 5 Mo : un CV fait rarement plus de quelques centaines de Ko


def etat() -> dict:
    # Les chemins sont passés explicitement : les tests les remplacent par des fichiers temporaires
    en_cache = profil_en_cache(CHEMIN_CV)
    return {
        "cv": CHEMIN_CV.exists(),
        "profil": en_cache[0] if en_cache else None,
        "complements": profil_module.complements(),
        "signature": CHEMIN_SIGNATURE.read_text(encoding="utf-8").strip() if CHEMIN_SIGNATURE.exists() else "",
        "modele_cv": CHEMIN_MODELE.exists(),
    }


def extraire() -> None:
    """Claude lit le CV et en extrait le profil (≈ 30 s), une fois par version du CV."""
    with claude_au_travail():
        charger_profil(CHEMIN_CV)


@router.get("/profil")
def lire_profil() -> EtatProfil:
    """Le profil extrait du CV actuel, et ce qui l'accompagne. Sans appel à Claude."""
    return etat()


@router.put("/profil/cv")
def importer_cv(fichier: UploadFile) -> EtatProfil:
    """« Importer ce CV » : le PDF remplace le CV actuel, puis Claude en extrait le profil. Le fichier est contrôlé
    avant de remplacer quoi que ce soit : un mauvais fichier laisse le CV actuel intact."""
    contenu = fichier.file.read(TAILLE_MAX + 1)
    if len(contenu) > TAILLE_MAX:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Fichier trop lourd : 5 Mo au plus.")
    if not contenu.startswith(b"%PDF"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Ce fichier n'est pas un PDF.")
    CHEMIN_CV.parent.mkdir(parents=True, exist_ok=True)
    provisoire = CHEMIN_CV.with_suffix(".import.pdf")
    provisoire.write_bytes(contenu)
    try:
        texte = lire_cv(provisoire)
    except (PyPdfError, ValueError, KeyError):  # PDF abîmé : traité comme un PDF sans texte
        texte = ""
    if not texte.strip():
        provisoire.unlink()
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Aucun texte lisible dans ce PDF (CV scanné ?) : exporte-le en PDF depuis ton traitement de texte.",
        )
    provisoire.replace(CHEMIN_CV)  # remplace l'ancien CV d'un coup, jamais à moitié écrit
    try:
        extraire()
    except HTTPException as erreur:
        # Le CV est importé, seule l'extraction a échoué : « Extraire le profil » la relance
        raise HTTPException(erreur.status_code, f"CV importé, mais pas encore lu : {erreur.detail}") from erreur
    return etat()


@router.post("/profil/extraction")
def extraire_profil() -> EtatProfil:
    """« Extraire le profil » : relance la lecture du CV par Claude, par exemple après un échec."""
    if not CHEMIN_CV.exists():
        raise HTTPException(status.HTTP_409_CONFLICT, "Aucun CV : importe d'abord ton CV en PDF.")
    extraire()
    return etat()


@router.put("/profil/complements")
def enregistrer_complements(complements: TexteLibre) -> EtatProfil:
    """Ce que le CV ne dit pas encore. Envoyé à Claude avec le profil : emails, notation, lettre et CV adapté."""
    profil_module.enregistrer_complements(complements.texte)
    return etat()


@router.put("/profil/signature")
def enregistrer_signature(signature: TexteLibre) -> EtatProfil:
    """La signature ajoutée à la fin des emails et des relances. Jamais envoyée à Claude."""
    CHEMIN_SIGNATURE.parent.mkdir(parents=True, exist_ok=True)
    CHEMIN_SIGNATURE.write_text(signature.texte.strip() + "\n", encoding="utf-8")
    return etat()


@router.put("/profil/modele")
def importer_modele(fichier: UploadFile) -> EtatProfil:
    """L'export HTML du CV (Claude Design) : le CV adapté reprend exactement ce design, seuls les textes changent."""
    contenu = fichier.file.read(TAILLE_MAX + 1)
    if len(contenu) > TAILLE_MAX:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Fichier trop lourd : 5 Mo au plus.")
    try:
        page = cv_modele.deballer(contenu.decode("utf-8"))
    except cv_modele.ErreurModele as erreur:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(erreur)) from erreur
    except (ValueError, KeyError) as erreur:  # pas de l'UTF-8, ou un export abîmé
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Ce fichier n'est pas un export Claude Design lisible."
        ) from erreur
    CHEMIN_MODELE.parent.mkdir(parents=True, exist_ok=True)
    CHEMIN_MODELE.write_text(page, encoding="utf-8")
    return etat()
