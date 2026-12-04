"""Parcours de l'interface sans navigateur (streamlit.testing), sur une copie temporaire de la base.

Aucun appel à Claude, à Outlook ni aux API payantes : ils sont remplacés par des doublures. Rien n'est écrit
dans data/alternance.db.
    .venv\\Scripts\\python.exe scripts\\test_interface.py
"""

import contextlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
BASE = Path(tempfile.mkdtemp()) / "test.db"
shutil.copy(RACINE / "data" / "alternance.db", BASE)
os.environ["ALTERNANCE_DB"] = str(BASE)  # avant tout import de src : src.config lit ce chemin au chargement
sys.path.insert(0, str(RACINE))
sys.stdout.reconfigure(encoding="utf-8")

from streamlit.testing.v1 import AppTest
from streamlit.util import calc_hash

import src.automatisation as automatisation
import src.candidatures.envoi as envoi
import src.candidatures.preparation as preparation
import src.destinataires.contacts as contacts
import src.destinataires.hunter as hunter
import src.destinataires.prospeo as prospeo
import src.ia.llm_client as llm_client


def interdit(*args, **kwargs):
    raise AssertionError("appel à Claude pendant le test")


llm_client._generer_json = interdit
llm_client.discuter = interdit
lancements, envois = [], []
preparation.lancer_en_arriere_plan = lambda: lancements.append(1)
automatisation.executer = lambda **kwargs: {}
automatisation.tache_planifiee_active = lambda: True
envoi.envoyer = lambda *args, **kwargs: envois.append((args, kwargs))
envoi.outlook_ouvert = contextlib.nullcontext
contacts.dirigeants = lambda siret: [{"nom": "Martin", "prenoms": "Olivier", "qualite": "Président"}]
hunter.quota = lambda: {"recherches": 5, "verifications": 10}
prospeo.quota = lambda: {"credits": 50}
import interface.candidatures as candidatures

candidatures.PAUSE_ENTRE_ENVOIS = 0

base = sqlite3.connect(BASE)
echecs = []


def verifier(nom: str, condition: bool, detail="") -> None:
    print(("ok   " if condition else "ÉCHEC") + f" {nom}" + (f" · {detail}" if detail else ""))
    if not condition:
        echecs.append(nom)


def sans_exception(at, nom: str) -> None:
    verifier(f"{nom} : aucune exception", not at.exception, "; ".join(str(e.value)[:300] for e in at.exception))


def carte(at) -> str | None:
    """Nom de l'entreprise affichée (le sous-titre de la carte)."""
    return next((s.value for s in at.subheader), None)


def bouton(at, libelle: str):
    return next((b for b in at.button if b.label == libelle), None)


def canal_propose(at, libelle: str) -> bool:
    """Le filtre de la file propose-t-il ce canal ? (AppTest donne les libellés affichés, « Par email (8) »)"""
    return any(option.startswith(libelle) for option in at.segmented_control(key="filtre_canal").options)


def aller(at, url_path: str):
    """AppTest.switch_page ne connaît que les pages-fichiers : on vise la page par son url_path."""
    at._page_hash = calc_hash(url_path)
    return at.run()


def parcourir_la_file(at, premiere: str) -> None:
    entreprise_id = at.session_state["courante"]
    for outil in ["Contacts", "LinkedIn", "Lettre", "CV adapté", "Refaire"]:
        at.segmented_control(key=f"outil-{entreprise_id}").set_value(outil).run()
        sans_exception(at, f"outil {outil}")
    at.segmented_control(key=f"outil-{entreprise_id}").set_value(None).run()

    taille = len(next(s for s in at.selectbox if s.label == "Aller à").options)
    bouton(at, "Passer").click().run()
    sans_exception(at, "Passer")
    verifier("« Passer » affiche la suivante", carte(at) != premiere or taille == 1, f"{premiere} → {carte(at)}")

    if canal_propose(at, "Par email"):
        at.segmented_control(key="filtre_canal").set_value("email").run()
        nom, avant = carte(at), len(envois)
        bouton(at, "Envoyer").click().run()
        sans_exception(at, "Envoyer")
        verifier("email envoyé (simulé), CV joint", len(envois) == avant + 1 and envois[-1][1].get("piece_jointe"))
        verifier("la suivante s'affiche", carte(at) != nom, carte(at))
    else:
        print("  (aucune candidature par email dans la file : envoi non testé)")

    if canal_propose(at, "Sur leur site"):
        at.segmented_control(key="filtre_canal").set_value("site").run()
        bouton(at, "J'ai postulé sur leur site").click().run()
        sans_exception(at, "Postulé sur leur site")
        ligne = base.execute("SELECT canal, destinataire FROM candidatures ORDER BY id DESC LIMIT 1").fetchone()
        verifier("candidature par formulaire enregistrée", ligne == ("formulaire", "formulaire du site"), ligne)

    nom = carte(at)
    if nom is None:
        return
    bouton(at, "Pas pour moi").click().run()
    sans_exception(at, "Pas pour moi")
    statut = base.execute("SELECT p.statut FROM preparations p JOIN entreprises e ON e.id = p.entreprise_id "
                          "WHERE e.nom = ?", (nom,)).fetchone()
    verifier("entreprise écartée et retirée de la file", statut == ("écartée",) and carte(at) != nom, nom)


def tester_envoi_groupe() -> None:
    """Trois candidatures prêtes reçoivent une adresse de recrutement publiée et vérifiée (fictive), puis partent
    ensemble : liste, confirmation, envois simulés, candidatures enregistrées."""
    pretes = [r[0] for r in base.execute(
        """SELECT e.id FROM entreprises e LEFT JOIN preparations p ON p.entreprise_id = e.id
           WHERE e.derniere_vue = (SELECT MAX(derniere_vue) FROM entreprises) AND e.exclusion IS NULL
             AND EXISTS (SELECT 1 FROM emails m WHERE m.entreprise_id = e.id)
             AND NOT EXISTS (SELECT 1 FROM candidatures c WHERE c.entreprise_id = e.id)
             AND (p.statut IS NULL OR p.statut NOT IN ('en attente', 'en cours', 'écartée')) LIMIT 3""")]
    if len(pretes) < 2:
        print("  (moins de 2 candidatures prêtes dans la base : envoi groupé non testé)")
        return
    for rang, entreprise_id in enumerate(pretes):
        publiee = [{"adresse": f"recrutement{rang}@exemple.test", "usage": "recrutement", "source": "https://exemple.test",
                    "verifiee": True}]
        base.execute("UPDATE emails SET emails_publics = ?, personnalise = 1 WHERE id = (SELECT MAX(id) FROM emails "
                     "WHERE entreprise_id = ?)", (json.dumps(publiee), entreprise_id))
    base.commit()

    at = AppTest.from_file(str(RACINE / "app.py"), default_timeout=60).run()
    mode = at.segmented_control(key="mode_envoi")
    mode.set_value("groupe").run()
    sans_exception(at, "mode envoi groupé")
    coches = [c for c in at.checkbox if c.key and c.key.startswith("groupe-")]
    verifier("les emails prêts sont listés et cochés", len(coches) >= len(pretes) and all(c.value for c in coches),
             f"{len(coches)} lignes")
    avant_envois = len(envois)
    avant = base.execute("SELECT COUNT(*) FROM candidatures").fetchone()[0]
    at.button(key="envoyer-groupe").click().run()
    verifier("confirmation demandée avant l'envoi", at.button(key="confirmer-envoi-groupe") is not None
             and len(envois) == avant_envois)
    at.button(key="confirmer-envoi-groupe").click().run()
    sans_exception(at, "envoi groupé")
    apres = base.execute("SELECT COUNT(*) FROM candidatures").fetchone()[0]
    verifier("tous partis (simulés), CV joints, candidatures enregistrées",
             len(envois) - avant_envois == len(coches) and apres - avant == len(coches)
             and all(k.get("piece_jointe") for _, k in envois[avant_envois:]), f"{len(envois) - avant_envois} envois")
    verifier("bilan affiché", any("envoyé" in s.value for s in at.success), [s.value[:60] for s in at.success])
    destinataires = [a[0] for a, _ in envois[avant_envois:]]
    verifier("chacun à sa propre adresse", len(set(destinataires)) == len(destinataires), destinataires)


def main() -> None:
    at = AppTest.from_file(str(RACINE / "app.py"), default_timeout=60).run()
    sans_exception(at, "À envoyer")
    premiere = carte(at)
    verifier("une candidature affichée", premiere is not None, premiere)
    if premiere is None:  # file vide : rien à enchaîner, on passe aux autres pages
        print("  (aucune candidature prête dans la base : parcours de la file non testé)")
    else:
        parcourir_la_file(at, premiere)

    for page in ["entreprises", "offres", "suivi", "entretien", "cv", "profil"]:
        aller(at, page)
        sans_exception(at, f"page {page}")

    libre = base.execute("SELECT e.id FROM entreprises e LEFT JOIN emails m ON m.entreprise_id = e.id LEFT JOIN "
                         "preparations p ON p.entreprise_id = e.id WHERE m.id IS NULL AND p.statut IS NULL").fetchone()[0]
    at.session_state["fiche"] = libre
    aller(at, "entreprises")
    sans_exception(at, "fiche d'une entreprise non préparée")
    bouton(at, "Préparer avec Claude").click().run()
    en_file = base.execute("SELECT statut FROM preparations WHERE entreprise_id = ?", (libre,)).fetchone()
    verifier("« Préparer avec Claude » met en file et lance l'arrière-plan", en_file == ("en attente",) and lancements)

    tester_envoi_groupe()

    print("\n" + ("Tout est OK" if not echecs else f"{len(echecs)} échec(s) : {', '.join(echecs)}"))
    sys.exit(1 if echecs else 0)


if __name__ == "__main__":
    main()
