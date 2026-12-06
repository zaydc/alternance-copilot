// Depuis le détail d'une offre : Claude rédige la lettre ou adapte le CV à cette offre.
// Chaque requête dure le temps du travail de Claude (20 s à 1 min) : la page attend la réponse
import { useState } from 'react'
import { Cv, Lettre } from './Documents'
import type { components } from './schema-api'

type Documents = components['schemas']['DocumentsOffre']

const OUTILS = { lettre: 'Lettre', cv: 'CV adapté' } as const
type Outil = keyof typeof OUTILS

export default function DocumentsOffre({ offreId }: { offreId: string }) {
  const [outil, setOutil] = useState<Outil | null>(null)
  // null : pas encore lus. Ils ne le sont qu'à l'ouverture d'un outil, pas à chaque offre parcourue
  const [documents, setDocuments] = useState<Documents | null>(null)
  const [enCours, setEnCours] = useState<string | null>(null)
  const [erreur, setErreur] = useState<string | null>(null)
  const [bilan, setBilan] = useState<string | null>(null)
  const base = `/api/offres/${offreId}`

  async function lireDocuments() {
    try {
      const reponse = await fetch(`${base}/documents`)
      const corps = await reponse.json()
      if (reponse.ok) {
        setDocuments(corps)
      } else {
        setErreur(corps.detail)
      }
    } catch {
      setErreur("L'API ne répond pas.")
    }
  }

  function ouvrir(nom: Outil) {
    // Un second clic sur l'outil ouvert le referme
    setOutil(nom === outil ? null : nom)
    if (nom !== outil && documents === null) {
      void lireDocuments()
    }
  }

  async function lancer(document: Outil, attente: string, termine: string) {
    setEnCours(attente)
    setErreur(null)
    setBilan(null)
    try {
      const reponse = await fetch(`${base}/${document}`, { method: 'POST' })
      const corps = await reponse.json()
      if (!reponse.ok) {
        setErreur(corps.detail)
        return
      }
      // Seule la lettre a une alerte : elle déborde d'une page
      setBilan(corps.alerte ?? termine)
      // La réponse est le nouveau document : inutile de tout relire
      setDocuments((avant) => ({ lettre: null, cv: null, ...avant, [document]: corps }))
    } catch {
      setErreur("L'API ne répond pas.")
    } finally {
      setEnCours(null)
    }
  }

  const occupe = enCours !== null

  return (
    <section aria-label="Lettre et CV">
      <h3>Candidater avec Claude</h3>
      <div className="vues">
        {(Object.keys(OUTILS) as Outil[]).map((nom) => (
          <button key={nom} type="button" aria-pressed={nom === outil} onClick={() => ouvrir(nom)}>
            {OUTILS[nom]}
          </button>
        ))}
      </div>
      {erreur && (
        <p role="alert" className="alerte">
          {erreur}
        </p>
      )}
      {(enCours ?? bilan) && <output className="alerte">{enCours ?? bilan}</output>}
      {outil && documents && (
        <div className="outil">
          {outil === 'lettre' && (
            <Lettre
              pdf={`${base}/lettre`}
              lettre={documents.lettre}
              presentation="Si la candidature en demande une : une page, à partir de l'offre et de ton profil."
              occupe={occupe}
              onRediger={() =>
                lancer('lettre', 'Claude rédige la lettre (20 à 40 s).', 'Lettre rédigée.')
              }
            />
          )}
          {outil === 'cv' && (
            <Cv
              pdf={`${base}/cv`}
              cv={documents.cv}
              presentation="Claude réécrit des textes de ton CV pour cette offre. La mise en page ne change pas, et une compétence demandée par l'offre que tu n'as pas confirmée n'est jamais ajoutée."
              bouton="Adapter mon CV à cette offre"
              occupe={occupe}
              onAdapter={() => lancer('cv', 'Claude adapte ton CV (environ 1 min).', 'CV adapté.')}
            />
          )}
        </div>
      )}
    </section>
  )
}
