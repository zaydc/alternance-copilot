import { useEffect, useState } from 'react'
import type { components } from './schema-api'

type CandidatureSuivie = components['schemas']['CandidatureSuivie']

// Statuts d'une candidature qui attend encore une réponse
const EN_COURS = ['envoyée', 'relancée']

// Les statuts que l'API accepte (ChangementStatut, côté Python)
const STATUTS = ['envoyée', 'relancée', 'entretien', 'refus', 'sans suite']

// Relances proposées au plus pour une candidature (bd.MAX_RELANCES, côté Python)
const MAX_RELANCES = 2

export default function PageSuivi() {
  const [candidatures, setCandidatures] = useState<CandidatureSuivie[]>([])
  const [erreur, setErreur] = useState<string | null>(null)
  const [enCours, setEnCours] = useState<number[]>([])

  useEffect(() => {
    async function charger() {
      const reponse = await fetch('/api/candidatures')
      const donnees = await reponse.json()
      if (reponse.ok) {
        setCandidatures(donnees)
      } else {
        setErreur(donnees.detail)
      }
    }
    charger().catch(() => setErreur("L'API ne répond pas."))
  }, [])

  // Remplace une candidature par la version à jour renvoyée par l'API.
  // Forme (actuelles) => ... : Claude met quelques secondes à rédiger, la liste a pu changer entre-temps
  function remplacer(nouvelle: CandidatureSuivie) {
    setCandidatures((actuelles) =>
      actuelles.map((candidature) => (candidature.id === nouvelle.id ? nouvelle : candidature)),
    )
  }
  async function changerStatut(id: number, statut: string) {
    try {
      const reponse = await fetch(`/api/candidatures/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ statut }),
      })
      const donnees = await reponse.json()
      if (reponse.ok) {
        remplacer(donnees)
      } else {
        setErreur("Le statut n'a pas pu être changé.")
      }
    } catch {
      setErreur("L'API ne répond pas.")
    }
  }

  // « Rédiger la relance », « Réécrire » et « Relance envoyée » : l'API renvoie la candidature à jour
  async function poster(id: number, url: string) {
    setEnCours((ids) => [...ids, id])
    setErreur(null)
    try {
      const reponse = await fetch(url, { method: 'POST' })
      const donnees = await reponse.json()
      if (reponse.ok) {
        remplacer(donnees)
      } else {
        setErreur(donnees.detail)
      }
    } catch {
      setErreur("L'API ne répond pas.")
    } finally {
      setEnCours((ids) => ids.filter((x) => x !== id))
    }
  }

  const aRelancer = candidatures.filter((candidature) => candidature.a_relancer)

  const compteurs = [
    { libelle: 'Candidatures', valeur: candidatures.length },
    {
      libelle: 'En attente de réponse',
      valeur: candidatures.filter((candidature) => EN_COURS.includes(candidature.statut)).length,
    },
    {
      libelle: 'Entretiens',
      valeur: candidatures.filter((candidature) => candidature.statut === 'entretien').length,
    },
    {
      libelle: 'Refus',
      valeur: candidatures.filter((candidature) => candidature.statut === 'refus').length,
    },
    {
      libelle: 'À relancer',
      valeur: aRelancer.length,
    },
  ]

  return (
    <main className="page">
      <header className="entete">
        <h1>Suivi</h1>
      </header>
      {erreur && (
        <p role="alert" className="alerte">
          {erreur}
        </p>
      )}
      <dl className="scores compteurs">
        {compteurs.map(({ libelle, valeur }) => (
          <div key={libelle}>
            <dt>{libelle}</dt>
            <dd>{valeur}</dd>
          </div>
        ))}
      </dl>
      <h2 className="titre-section">À relancer ({aRelancer.length})</h2>
      {aRelancer.length === 0 && <p className="alerte">Rien à relancer aujourd'hui.</p>}
      <div className="relances">
        {aRelancer.map((candidature) => (
          <CarteRelance
            key={candidature.id}
            candidature={candidature}
            occupee={enCours.includes(candidature.id)}
            onRediger={() => poster(candidature.id, `/api/candidatures/${candidature.id}/relance`)}
            onEnvoyee={() =>
              poster(candidature.id, `/api/candidatures/${candidature.id}/relance/envoi`)
            }
          />
        ))}
      </div>
      <h2 className="titre-section">Toutes les candidatures</h2>
      <div className="cadre-tableau">
        <table className="tableau">
          <thead>
            <tr>
              <th>Candidature</th>
              <th>Canal</th>
              <th>Destinataire</th>
              <th>Envoyée le</th>
              <th>Relances</th>
              <th>Statut</th>
            </tr>
          </thead>
          <tbody>
            {candidatures.map((candidature) => (
              <tr key={candidature.id}>
                <td>{candidature.nom}</td>
                <td>{candidature.canal}</td>
                <td>{candidature.destinataire}</td>
                <td className="mono">
                  {new Date(candidature.date_envoi).toLocaleDateString('fr-FR')}
                </td>
                <td className="mono">{candidature.nb_relances}</td>
                <td>
                  <select
                    aria-label={`Statut de ${candidature.nom}`}
                    value={candidature.statut}
                    onChange={(evenement) => changerStatut(candidature.id, evenement.target.value)}
                  >
                    {STATUTS.map((statut) => (
                      <option key={statut} value={statut}>
                        {statut}
                      </option>
                    ))}
                  </select>
                  {candidature.a_relancer && <span className="tag">À relancer</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </main>
  )
}

function CarteRelance({
  candidature,
  occupee,
  onRediger,
  onEnvoyee,
}: {
  candidature: CandidatureSuivie
  occupee: boolean
  onRediger: () => void
  onEnvoyee: () => void
}) {
  const [copiee, setCopiee] = useState(false)
  const relance = candidature.relance

  async function copier() {
    if (relance) {
      await navigator.clipboard.writeText(`Objet : ${relance.objet}\n\n${relance.corps}`)
      setCopiee(true)
    }
  }

  function reecrire() {
    setCopiee(false)
    onRediger()
  }

  return (
    <article className="relance">
      <div className="relance-haut">
        <div>
          <h3>{candidature.nom}</h3>
          <p className="meta">
            <span>{candidature.canal}</span>
            {candidature.destinataire && <span>{candidature.destinataire}</span>}
            <span className="mono">
              {new Date(candidature.date_envoi).toLocaleDateString('fr-FR')}
            </span>
            <span>
              Relance {candidature.nb_relances + 1} sur {MAX_RELANCES}
            </span>
          </p>
        </div>
        <div className="relance-actions">
          {relance ? (
            <>
              <button type="button" className="bouton" onClick={reecrire} disabled={occupee}>
                Réécrire
              </button>
              <button type="button" className="bouton" onClick={copier} disabled={occupee}>
                {copiee ? 'Copiée' : 'Copier'}
              </button>
              <button
                type="button"
                className="bouton bouton-principal"
                onClick={onEnvoyee}
                disabled={occupee}
              >
                Relance envoyée
              </button>
            </>
          ) : (
            <button type="button" className="bouton" onClick={onRediger} disabled={occupee}>
              {occupee ? 'Rédaction en cours' : 'Rédiger la relance'}
            </button>
          )}
        </div>
      </div>
      {relance && (
        <div className="brouillon">
          <p className="brouillon-objet">Objet : {relance.objet}</p>
          <p className="brouillon-corps">{relance.corps}</p>
        </div>
      )}
    </article>
  )
}
