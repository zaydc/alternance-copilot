// Les outils de la fiche : les contacts de l'entreprise, et Claude qui rédige la lettre, adapte le CV ou
// refait l'email.
// Chaque requête dure le temps du travail de Claude (20 s à 2 min) : la page attend la réponse
import { useState } from 'react'
import Contacts from './Contacts'
import type { components } from './schema-api'

type Fiche = components['schemas']['Fiche']
type LettreRedigee = components['schemas']['LettreRedigee']
type CvAdapte = components['schemas']['CvAdapte']

// Un outil ouvert à la fois, comme les vues de la page Entreprises
const OUTILS = {
  contacts: 'Contacts',
  lettre: 'Lettre',
  cv: 'CV adapté',
  email: "Refaire l'email",
} as const
type Outil = keyof typeof OUTILS

function date(iso: string) {
  return new Date(iso).toLocaleDateString('fr-FR')
}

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
              entrepriseId={id}
              lettre={fiche.lettre_redigee}
              occupe={occupe}
              onRediger={() =>
                lancer('lettre', 'Claude rédige la lettre (20 à 40 s).', 'Lettre rédigée.')
              }
            />
          )}
          {outil === 'cv' && (
            <Cv
              entrepriseId={id}
              cv={fiche.cv_adapte}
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

function Lettre({
  entrepriseId,
  lettre,
  occupe,
  onRediger,
}: {
  entrepriseId: string
  lettre: LettreRedigee | null
  occupe: boolean
  onRediger: () => void
}) {
  return (
    <>
      {lettre ? (
        <>
          <p className="meta">
            <span>Rédigée le {date(lettre.date)}</span>
            {lettre.versions > 1 && <span>{lettre.versions} versions</span>}
          </p>
          <div className="brouillon">
            <p className="brouillon-objet">Objet : {lettre.objet}</p>
            {lettre.paragraphes.map((paragraphe) => (
              <p key={paragraphe} className="brouillon-corps">
                {paragraphe}
              </p>
            ))}
          </div>
          <Pdf
            url={`/api/entreprises/${entrepriseId}/lettre`}
            present={lettre.pdf}
            nom="la lettre"
          />
        </>
      ) : (
        <p>
          Pour les formulaires qui en demandent une : une page, à partir de la même recherche que
          l'email.
        </p>
      )}
      <div className="actions">
        <button
          type="button"
          className="bouton bouton-principal"
          disabled={occupe}
          onClick={onRediger}
        >
          {lettre ? 'Regénérer la lettre' : 'Rédiger la lettre de motivation'}
        </button>
        <span className="meta">20 à 40 s, sur le quota de Claude</span>
      </div>
    </>
  )
}

function Cv({
  entrepriseId,
  cv,
  occupe,
  onAdapter,
}: {
  entrepriseId: string
  cv: CvAdapte | null
  occupe: boolean
  onAdapter: () => void
}) {
  return (
    <>
      {cv ? (
        <>
          <p className="meta">
            <span>Adapté le {date(cv.date)}</span>
            {cv.versions > 1 && <span>{cv.versions} versions</span>}
          </p>
          {cv.alertes.map((alerte) => (
            <p key={alerte} className="alerte">
              {alerte}
            </p>
          ))}
          {cv.conseil && <p className="justification">Conseil : {cv.conseil}</p>}
          <Pdf url={`/api/entreprises/${entrepriseId}/cv`} present={cv.pdf} nom="le CV" />
          <h3>Ce qui a changé</h3>
          {cv.changements.length === 0 && <p className="meta">Aucun texte modifié.</p>}
          <ul className="changements">
            {cv.changements.map((changement) => (
              <li key={changement.section + changement.avant}>
                <p className="meta">{changement.section}</p>
                {/* <del> et <ins> : un texte retiré et un texte ajouté, au sens du HTML */}
                <del>{changement.avant}</del>
                <ins>{changement.apres}</ins>
                <p className="meta">{changement.pourquoi}</p>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p>
          Claude réécrit des textes de ton CV pour cette entreprise. La mise en page ne change pas,
          et une compétence que tu n'as pas confirmée n'est jamais ajoutée.
        </p>
      )}
      <div className="actions">
        <button
          type="button"
          className="bouton bouton-principal"
          disabled={occupe}
          onClick={onAdapter}
        >
          {cv ? 'Regénérer le CV' : 'Adapter mon CV à cette entreprise'}
        </button>
        <span className="meta">Environ 1 min, sur le quota de Claude</span>
      </div>
    </>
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

// Le PDF servi par l'API, ou la raison de son absence (fichier supprimé de data/ depuis)
function Pdf({ url, present, nom }: { url: string; present: boolean; nom: string }) {
  return present ? (
    <div className="pieces">
      <a className="bouton" href={url} download>
        Télécharger le PDF
      </a>
    </div>
  ) : (
    <p className="alerte">Le fichier PDF a été supprimé : regénère {nom}.</p>
  )
}
