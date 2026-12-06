import { useEffect, useState } from 'react'
import type { components } from './schema-api'

type CandidatureSuivie = components['schemas']['CandidatureSuivie']

// Statuts d'une candidature qui attend encore une réponse
const EN_COURS = ['envoyée', 'relancée']

// Les statuts que l'API accepte (ChangementStatut, côté Python)
const STATUTS = ['envoyée', 'relancée', 'entretien', 'refus', 'sans suite']

export default function PageSuivi() {
  const [candidatures, setCandidatures] = useState<CandidatureSuivie[]>([])
  const [erreur, setErreur] = useState<string | null>(null)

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

  async function changerStatut(id: number, statut: string) {
    try {
      const reponse = await fetch(`/api/candidatures/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ statut }),
      })
      const donnees = await reponse.json()
      if (reponse.ok) {
        setCandidatures(
          candidatures.map((candidature) => (candidature.id === id ? donnees : candidature)),
        )
      } else {
        setErreur("Le statut n'a pas pu être changé.")
      }
    } catch {
      setErreur("L'API ne répond pas.")
    }
  }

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
      valeur: candidatures.filter((candidature) => candidature.a_relancer).length,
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
