import { useEffect, useState } from 'react'
import type { components } from './schema-api'

type Offre = components['schemas']['Offre']
type Candidature = components['schemas']['Candidature']

export default function App() {
  const [offres, setOffres] = useState<Offre[]>([])
  const [erreur, setErreur] = useState<string | null>(null)
  const [jours, setJours] = useState(14)

  useEffect(() => {
    async function charger() {
      const reponse = await fetch(`/api/offres?jours=${jours}`)
      const donnees = await reponse.json()
      if (reponse.ok) {
        setOffres(donnees)
      } else {
        setErreur(donnees.detail)
      }
    }
    charger().catch(() => setErreur("L'API ne répond pas."))
  }, [jours])
  function marquerPostulee(offreId: string, candidature: Candidature) {
    setOffres(
      offres.map((offre) => (offre.offre_id === offreId ? { ...offre, candidature } : offre)),
    )
  }

  return (
    <main>
      <h1>Offres</h1>
      <label>
        Publiées depuis{' '}
        <select value={jours} onChange={(evenement) => setJours(Number(evenement.target.value))}>
          <option value={3}>3 jours</option>
          <option value={7}>1 semaine</option>
          <option value={14}>2 semaines</option>
        </select>
      </label>
      {erreur && <p role="alert">{erreur}</p>}
      <div>
        {offres.map((offre) => (
          <CarteOffre
            key={offre.offre_id}
            offre={offre}
            onPostule={(candidature) => marquerPostulee(offre.offre_id, candidature)}
          />
        ))}
      </div>
    </main>
  )
}

function CarteOffre({
  offre,
  onPostule,
}: {
  offre: Offre
  onPostule: (candidature: Candidature) => void
}) {
  async function postuler() {
    const reponse = await fetch(`/api/offres/${offre.offre_id}/candidature`, { method: 'POST' })
    if (reponse.ok) {
      onPostule(await reponse.json())
    }
  }

  return (
    <article>
      <h2>
        {offre.score} : {offre.titre}
      </h2>
      <p>
        {offre.entreprise || 'Entreprise non communiquée'}, {offre.adresse}, à {offre.distance_km}{' '}
        km (via {offre.source})
      </p>
      <p>{offre.justification}</p>
      <p>
        Technique {offre.score_technique}, niveau {offre.score_niveau}, distance{' '}
        {offre.score_distance}, rythme {offre.score_rythme}
      </p>
      <h3>Points forts</h3>
      <ul>
        {offre.points_forts.map((point) => (
          <li key={point}>{point}</li>
        ))}
      </ul>
      <h3>Points de vigilance</h3>
      <ul>
        {offre.points_vigilance.map((point) => (
          <li key={point}>{point}</li>
        ))}
      </ul>
      {offre.url_candidature && (
        <a href={offre.url_candidature} target="_blank" rel="noreferrer">
          Voir l'offre
        </a>
      )}
      {offre.candidature ? (
        <p>
          Postulé le {new Date(offre.candidature.date_envoi).toLocaleDateString('fr-FR')} (
          {offre.candidature.statut})
        </p>
      ) : (
        <button type="button" onClick={postuler}>
          J'ai postulé
        </button>
      )}
    </article>
  )
}
