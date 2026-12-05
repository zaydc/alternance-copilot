import { useEffect, useState } from 'react'
import type { components } from './schema-api'

type Offre = components['schemas']['Offre']

export default function App() {
  const [offres, setOffres] = useState<Offre[]>([])

  useEffect(() => {
    fetch('/api/offres')
      .then((reponse) => reponse.json())
      .then((donnees: Offre[]) => setOffres(donnees))
  }, [])

  return (
    <main>
      <h1>Offres</h1>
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
