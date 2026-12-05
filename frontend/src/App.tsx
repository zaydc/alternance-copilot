import { useEffect, useState } from 'react'
import type { components } from './schema-api'

type Offre = components['schemas']['Offre']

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
      <ul>
        {offres.map((offre) => (
          <li key={offre.offre_id}>
            {offre.score} : {offre.titre}
            <br />
            {offre.entreprise || 'Entreprise non communiquée'}
            <br />
            {offre.justification}
          </li>
        ))}
      </ul>
    </main>
  )
}
