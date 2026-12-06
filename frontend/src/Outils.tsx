// Les outils de la fiche : les contacts de l'entreprise, et Claude qui rédige la lettre, adapte le CV ou
// refait l'email.
// Chaque requête dure le temps du travail de Claude (20 s à 2 min) : la page attend la réponse
import { useState } from 'react'
import Contacts from './Contacts'
import { Cv, Lettre } from './Documents'
import type { components } from './schema-api'

type Fiche = components['schemas']['Fiche']

// Un outil ouvert à la fois, comme les vues de la page Entreprises
const OUTILS = {
  contacts: 'Contacts',
  lettre: 'Lettre',
  cv: 'CV adapté',
  email: "Refaire l'email",
} as const
type Outil = keyof typeof OUTILS

export default function Outils({
  fiche,
  onTermine,
}: {
  fiche: Fiche
  // Relire la fiche : le nouveau document s'affiche, et le message préparé change après « Refaire l'email »
  onTermine: () => Promise<void>
}) {
  // Ni adresse ni site trouvés : les contacts sont ouverts d'office, c'est par là qu'il faut commencer
  const [outil, setOutil] = useState<Outil | null>(
    fiche.dossier?.canal === 'contact' ? 'contacts' : null,
  )
  // Ce que Claude est en train de faire : affiché pendant l'attente, et tous les boutons sont désactivés
  const [enCours, setEnCours] = useState<string | null>(null)
  const [erreur, setErreur] = useState<string | null>(null)
  const [bilan, setBilan] = useState<string | null>(null)
  const id = fiche.entreprise.id

  async function lancer(document: 'lettre' | 'cv' | 'email', attente: string, termine: string) {
    setEnCours(attente)
    setErreur(null)
    setBilan(null)
    try {
      const reponse = await fetch(`/api/entreprises/${id}/${document}`, { method: 'POST' })
      const corps = await reponse.json()
      if (!reponse.ok) {
        setErreur(corps.detail)
        return
      }
      // Seule la lettre a une alerte : elle déborde d'une page
      setBilan(corps.alerte ?? termine)
      await onTermine()
    } catch {
      setErreur("L'API ne répond pas.")
    } finally {
      setEnCours(null)
    }
  }

  const occupe = enCours !== null

  return (
    <section aria-label="Outils">
      <h2 className="titre-section">Outils</h2>
      <div className="vues">
        {(Object.keys(OUTILS) as Outil[]).map((nom) => (
          <button
            key={nom}
            type="button"
            aria-pressed={nom === outil}
            // Un second clic sur l'outil ouvert le referme
            onClick={() => setOutil(nom === outil ? null : nom)}
          >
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
      {outil && (
        <div className="detail outil">
          {outil === 'contacts' && <Contacts entrepriseId={id} onChange={onTermine} />}
          {outil === 'lettre' && (
            <Lettre
              pdf={`/api/entreprises/${id}/lettre`}
              lettre={fiche.lettre_redigee}
              presentation="Pour les formulaires qui en demandent une : une page, à partir de la même recherche que l'email."
              occupe={occupe}
              onRediger={() =>
                lancer('lettre', 'Claude rédige la lettre (20 à 40 s).', 'Lettre rédigée.')
              }
            />
          )}
          {outil === 'cv' && (
            <Cv
              pdf={`/api/entreprises/${id}/cv`}
              cv={fiche.cv_adapte}
              presentation="Claude réécrit des textes de ton CV pour cette entreprise. La mise en page ne change pas, et une compétence que tu n'as pas confirmée n'est jamais ajoutée."
              bouton="Adapter mon CV à cette entreprise"
              occupe={occupe}
              onAdapter={() => lancer('cv', 'Claude adapte ton CV (environ 1 min).', 'CV adapté.')}
            />
          )}
          {outil === 'email' && (
            <RefaireEmail
              versions={fiche.versions_email}
              occupe={occupe}
              onRefaire={() =>
                lancer(
                  'email',
                  "Claude refait la recherche et l'email (1 à 2 min).",
                  'Nouvel email rédigé : il remplace le précédent dans le message préparé.',
                )
              }
            />
          )}
        </div>
      )}
    </section>
  )
}

function RefaireEmail({
  versions,
  occupe,
  onRefaire,
}: {
  versions: number
  occupe: boolean
  onRefaire: () => void
}) {
  return (
    <>
      <p>
        Refaire la recherche sur l'entreprise et réécrire l'email, par exemple si Claude s'est
        trompé d'entreprise. Le CV adapté et la lettre ne changent pas.
      </p>
      {versions > 1 && <p className="meta">{versions} versions déjà rédigées</p>}
      <div className="actions">
        <button
          type="button"
          className="bouton bouton-principal"
          disabled={occupe}
          onClick={onRefaire}
        >
          Refaire la recherche et l'email
        </button>
        <span className="meta">1 à 2 min, recherche web sur le quota de Claude</span>
      </div>
    </>
  )
}
