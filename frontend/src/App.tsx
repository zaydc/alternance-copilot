import { useEffect, useState } from 'react'

type EtatApi = 'vérification…' | 'ok' | 'injoignable'

// Point de départ : vérifie seulement que le front joint l'API (proxy Vite vers FastAPI). À remplacer.
export default function App() {
  const [api, setApi] = useState<EtatApi>('vérification…')

  useEffect(() => {
    fetch('/api/sante')
      .then((reponse) => setApi(reponse.ok ? 'ok' : 'injoignable'))
      .catch(() => setApi('injoignable'))
  }, [])

  return (
    <main>
      <h1>Alternance Copilot</h1>
      <p>API : {api}</p>
    </main>
  )
}
