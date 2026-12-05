import { useEffect, useState } from 'react'
import type { components } from './schema-api'

type Offre = components['schemas']['Offre']

export default function App() {
  const [offres, setOffres] = useState<Offre[]>([])
  const [erreur, setErreur] = useState<string | null>(null)

  useEffect(() => {
    async function charger() {
      const reponse = await fetch('/api/offres')
      const donnees = await reponse.json()
      if (reponse.ok) {
        setOffres(donnees)
      } else {
        setErreur(donnees.detail)
      }
    }
    charger().catch(() => setErreur("L'API ne répond pas."))
  }, [])

  return (
    <main>
      <h1>Offres</h1>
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
