// La page Profil : le CV importé, ce que Claude en a extrait, et ce qui accompagne les candidatures
// (compléments, signature, modèle du CV adapté), et ce qui tourne tout seul. Pas de formulaire figé : la page
// montre ce que le CV contient
import { useEffect, useState } from 'react'
import Automatisation from './Automatisation'
import type { components } from './schema-api'

type EtatProfil = components['schemas']['EtatProfil']
type Profil = components['schemas']['Profil']

// Niveau européen visé → diplôme
const NIVEAUX: Record<number, string> = { 3: 'CAP', 4: 'Bac', 5: 'Bac+2', 6: 'Bac+3', 7: 'Bac+5' }

async function lireProfil(): Promise<EtatProfil> {
  const reponse = await fetch('/api/profil')
  if (!reponse.ok) {
    throw new Error((await reponse.json()).detail)
  }
  return reponse.json()
}

export default function PageProfil() {
  const [etat, setEtat] = useState<EtatProfil | null>(null)
  const [enCours, setEnCours] = useState<string | null>(null)
  const [erreur, setErreur] = useState<string | null>(null)
  const [bilan, setBilan] = useState<string | null>(null)

  useEffect(() => {
    lireProfil()
      .then(setEtat)
      .catch(() => setErreur("L'API ne répond pas."))
  }, [])

  // Chaque modification renvoie l'état complet du profil : la page l'affiche tel quel
  async function envoyer(url: string, init: RequestInit, attente: string, termine: string) {
    setEnCours(attente)
    setErreur(null)
    setBilan(null)
    try {
      const reponse = await fetch(url, init)
      const corps = await reponse.json()
      if (!reponse.ok) {
        // Une 422 de validation donne une liste d'erreurs, pas un texte
        setErreur(typeof corps.detail === 'string' ? corps.detail : "Requête refusée par l'API.")
        // Le CV a pu être importé même si Claude n'a pas pu le lire : l'état est relu
        setEtat(await lireProfil())
        return
      }
      setEtat(corps)
      setBilan(termine)
    } catch {
      setErreur("L'API ne répond pas.")
    } finally {
      setEnCours(null)
    }
  }

  // FormData : le fichier part en multipart, comme avec un formulaire HTML. Pas de Content-Type écrit à la
  // main : le navigateur l'ajoute lui-même, avec la frontière (boundary) qui sépare les parties
  function envoyerFichier(url: string, fichier: File, attente: string, termine: string) {
    const formulaire = new FormData()
    formulaire.append('fichier', fichier)
    return envoyer(url, { method: 'PUT', body: formulaire }, attente, termine)
  }

  function enregistrerTexte(url: string, texte: string, termine: string) {
    const init = {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ texte }),
    }
    return envoyer(url, init, 'Enregistrement.', termine)
  }

  const occupe = enCours !== null

  return (
    <main className="page profil">
      <header className="entete">
        <h1>Profil</h1>
        <p className="meta">
          Ce que Claude sait de toi, et ce qui tourne tout seul. Tout reste sur ce PC, dans data/.
        </p>
      </header>
      {erreur && (
        <p role="alert" className="alerte">
          {erreur}
        </p>
      )}
      {(enCours ?? bilan) && <output className="alerte">{enCours ?? bilan}</output>}
      {etat && (
        <div className="profil-grille">
          {etat.profil ? (
            <ProfilExtrait profil={etat.profil} />
          ) : (
            <section className="detail" aria-label="Profil extrait">
              <h2 className="detail-titre">Pas encore de profil</h2>
              <p>
                Importe ton CV en PDF : Claude en extrait ton profil, qui sert ensuite à noter les
                offres et à préparer tes candidatures.
              </p>
            </section>
          )}

          <div className="profil-reglages">
            <section className="detail" aria-label="CV">
              <h2 className="detail-titre">CV</h2>
              <p className="meta">
                {!etat.cv
                  ? 'Aucun CV importé.'
                  : etat.profil
                    ? 'Importé et lu par Claude. Il est joint aux candidatures sans CV adapté.'
                    : 'Le CV a changé depuis la dernière lecture : Claude doit le relire.'}
              </p>
              <ImportFichier
                libelle="CV en PDF"
                accept="application/pdf,.pdf"
                bouton={etat.cv ? 'Remplacer le CV' : 'Importer le CV'}
                occupe={occupe}
                onImporter={(fichier) =>
                  envoyerFichier(
                    '/api/profil/cv',
                    fichier,
                    'Claude lit ton CV (environ 30 s).',
                    'CV importé et lu : les offres seront renotées avec ce profil.',
                  )
                }
              />
              {etat.cv && !etat.profil && (
                <button
                  type="button"
                  className="bouton bouton-principal"
                  disabled={occupe}
                  onClick={() =>
                    envoyer(
                      '/api/profil/extraction',
                      { method: 'POST' },
                      'Claude lit ton CV (environ 30 s).',
                      'Profil extrait.',
                    )
                  }
                >
                  Extraire le profil
                </button>
              )}
            </section>

            <ZoneTexte
              titre="Compléments"
              aide="Ce que le CV ne dit pas encore : projet en cours, disponibilité, appétences, ou une correction du profil. Claude les lit avec le profil."
              valeur={etat.complements}
              exemple="Ex. : je reprends cette année une plateforme d'imagerie médicale en microservices."
              occupe={occupe}
              onEnregistrer={(texte) =>
                enregistrerTexte(
                  '/api/profil/complements',
                  texte,
                  'Compléments enregistrés : les offres seront renotées avec ce profil.',
                )
              }
            />

            <ZoneTexte
              titre="Signature"
              aide="Ajoutée à la fin des emails et des relances. Jamais envoyée à Claude."
              valeur={etat.signature}
              exemple={'Prénom Nom\nTéléphone, email'}
              occupe={occupe}
              onEnregistrer={(texte) =>
                enregistrerTexte('/api/profil/signature', texte, 'Signature enregistrée.')
              }
            />

            <section className="detail" aria-label="Modèle de CV">
              <h2 className="detail-titre">Modèle de CV</h2>
              <p className="meta">
                {etat.modele_cv
                  ? 'En place : le CV adapté reprend exactement ce design, seuls les textes changent.'
                  : "Facultatif : l'export HTML de ton CV depuis Claude Design. Sans lui, « Adapter mon CV » n'est pas disponible."}
              </p>
              <ImportFichier
                libelle="Export HTML du CV"
                accept=".html,text/html"
                bouton={etat.modele_cv ? 'Remplacer le modèle' : 'Importer le modèle'}
                occupe={occupe}
                onImporter={(fichier) =>
                  envoyerFichier(
                    '/api/profil/modele',
                    fichier,
                    'Import du modèle.',
                    'Modèle importé : le CV adapté reprendra ce design.',
                  )
                }
              />
            </section>

            <Automatisation />
          </div>
        </div>
      )}
    </main>
  )
}

// Seules les rubriques que le CV contient sont affichées : un CV sans projet n'a pas de rubrique Projets
function ProfilExtrait({ profil }: { profil: Profil }) {
  const competences = Object.entries(profil.competences)
  return (
    <section className="detail" aria-label="Profil extrait">
      <p className="entreprise">Extrait de ton CV par Claude</p>
      <h2 className="detail-titre">{profil.titre_recherche}</h2>
      <p className="meta">
        <span>{profil.formation}</span>
        <span>
          Niveau visé : {NIVEAUX[profil.niveau_diplome] ?? `niveau ${profil.niveau_diplome}`}
        </span>
        {profil.rythme_alternance && <span>Rythme : {profil.rythme_alternance}</span>}
      </p>

      {competences.length > 0 && (
        <>
          <h3>Compétences</h3>
          {competences.map(([categorie, liste]) => (
            <p key={categorie} className="competences">
              <span className="meta">{categorie}</span>
              <span className="tags-competence">
                {liste.map((competence) => (
                  <span key={competence} className="tag">
                    {competence}
                  </span>
                ))}
              </span>
            </p>
          ))}
        </>
      )}

      {profil.points_forts.length > 0 && (
        <>
          <h3>Points forts</h3>
          <ul>
            {profil.points_forts.map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
        </>
      )}

      {profil.experiences.length > 0 && (
        <>
          <h3>Expériences</h3>
          {profil.experiences.map((experience) => (
            <div key={`${experience.poste} ${experience.entreprise}`} className="element-profil">
              <p>
                <strong>{experience.poste}</strong>, {experience.entreprise}{' '}
                <span className="meta">{experience.periode}</span>
              </p>
              <ul>
                {experience.realisations.map((realisation) => (
                  <li key={realisation}>{realisation}</li>
                ))}
              </ul>
            </div>
          ))}
        </>
      )}

      {profil.projets.length > 0 && (
        <>
          <h3>Projets</h3>
          {profil.projets.map((projet) => (
            <div key={projet.nom} className="element-profil">
              <p>
                <strong>{projet.nom}</strong> ({projet.contexte}){' '}
                <span className="meta">{projet.technologies.join(', ')}</span>
              </p>
              <p>{projet.resultat}</p>
            </div>
          ))}
        </>
      )}

      {profil.langues.length > 0 && (
        <>
          <h3>Langues</h3>
          <p>{profil.langues.join(', ')}</p>
        </>
      )}

      <p className="meta pied-profil">
        Une erreur ou un oubli ? Écris-le dans les compléments : Claude les lit avec le profil.
      </p>
    </section>
  )
}

// Un champ fichier et son bouton : rien ne part avant le clic
function ImportFichier({
  libelle,
  accept,
  bouton,
  occupe,
  onImporter,
}: {
  libelle: string
  accept: string
  bouton: string
  occupe: boolean
  onImporter: (fichier: File) => void
}) {
  const [fichier, setFichier] = useState<File | null>(null)
  return (
    <div className="actions">
      <input
        type="file"
        aria-label={libelle}
        accept={accept}
        onChange={(evenement) => setFichier(evenement.target.files?.[0] ?? null)}
      />
      <button
        type="button"
        className="bouton bouton-principal"
        disabled={occupe || !fichier}
        onClick={() => fichier && onImporter(fichier)}
      >
        {bouton}
      </button>
    </div>
  )
}

// Un texte libre et son bouton, actif seulement s'il y a un changement à enregistrer
function ZoneTexte({
  titre,
  aide,
  valeur,
  exemple,
  occupe,
  onEnregistrer,
}: {
  titre: string
  aide: string
  valeur: string
  exemple: string
  occupe: boolean
  onEnregistrer: (texte: string) => void
}) {
  const [brouillon, setBrouillon] = useState(valeur)
  return (
    <section className="detail" aria-label={titre}>
      <h2 className="detail-titre">{titre}</h2>
      <p className="meta">{aide}</p>
      <textarea
        className="champ zone-texte"
        aria-label={titre}
        placeholder={exemple}
        value={brouillon}
        onChange={(evenement) => setBrouillon(evenement.target.value)}
      />
      <div className="actions">
        <button
          type="button"
          className="bouton bouton-principal"
          disabled={occupe || brouillon.trim() === valeur.trim()}
          onClick={() => onEnregistrer(brouillon)}
        >
          Enregistrer
        </button>
      </div>
    </section>
  )
}
