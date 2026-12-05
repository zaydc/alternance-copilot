import { useEffect, useState } from 'react'
import './App.css'
import type { components } from './schema-api'

type Offre = components['schemas']['Offre']
type Candidature = components['schemas']['Candidature']

export default function App() {
  const [offres, setOffres] = useState<Offre[]>([])
  const [erreur, setErreur] = useState<string | null>(null)
  const [jours, setJours] = useState(14)
  const [choisie, setChoisie] = useState<string | null>(null)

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

  // L'offre affichée à droite : celle choisie, ou la première si elle n'est pas (plus) dans la liste
  const offreChoisie = offres.find((offre) => offre.offre_id === choisie) ?? offres[0]

  return (
    <main className="page">
      <header className="entete">
        <h1>Offres</h1>
        <label className="filtre">
          <span>Publiées depuis</span>
          <select value={jours} onChange={(evenement) => setJours(Number(evenement.target.value))}>
            <option value={3}>3 jours</option>
            <option value={7}>1 semaine</option>
            <option value={14}>2 semaines</option>
          </select>
        </label>
      </header>
      {erreur && (
        <p role="alert" className="alerte">
          {erreur}
        </p>
      )}
      <div className="offres">
        <div className="liste">
          {offres.map((offre) => (
            <CarteOffre
              key={offre.offre_id}
              offre={offre}
              choisie={offre === offreChoisie}
              onChoisir={() => setChoisie(offre.offre_id)}
            />
          ))}
        </div>
        {offreChoisie && (
          <DetailOffre
            offre={offreChoisie}
            onPostule={(candidature) => marquerPostulee(offreChoisie.offre_id, candidature)}
          />
        )}
      </div>
    </main>
  )
}

function CarteOffre({
  offre,
  choisie,
  onChoisir,
}: {
  offre: Offre
  choisie: boolean
  onChoisir: () => void
}) {
  return (
    <article className={choisie ? 'carte carte-choisie' : 'carte'}>
      <div className="carte-haut">
        <p className="entreprise">{offre.entreprise || 'Entreprise non communiquée'}</p>
        <div className="carte-indicateurs">
          {offre.candidature && <span className="tag">Postulé</span>}
          <span className="mono">
            {offre.score}
            <span className="sur-cent">/100</span>
          </span>
        </div>
      </div>
      <h2 className="carte-titre">
        <button type="button" aria-current={choisie} onClick={onChoisir}>
          {offre.titre}
        </button>
      </h2>
      <Metadonnees offre={offre} />
    </article>
  )
}

function DetailOffre({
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
    <section className="detail" aria-label="Détail de l'offre">
      <p className="entreprise">{offre.entreprise || 'Entreprise non communiquée'}</p>
      <h2 className="detail-titre">{offre.titre}</h2>
      <Metadonnees offre={offre} />
      <dl className="scores">
        <div>
          <dt>Score</dt>
          <dd>{offre.score}</dd>
        </div>
        <div>
          <dt>Technique</dt>
          <dd>{offre.score_technique}</dd>
        </div>
        <div>
          <dt>Niveau</dt>
          <dd>{offre.score_niveau}</dd>
        </div>
        <div>
          <dt>Distance</dt>
          <dd>{offre.score_distance}</dd>
        </div>
        <div>
          <dt>Rythme</dt>
          <dd>{offre.score_rythme}</dd>
        </div>
      </dl>
      {offre.justification && <p className="justification">{offre.justification}</p>}
      {offre.points_forts.length > 0 && (
        <>
          <h3>Points forts</h3>
          <ul>
            {offre.points_forts.map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
        </>
      )}
      {offre.points_vigilance.length > 0 && (
        <>
          <h3>Points de vigilance</h3>
          <ul>
            {offre.points_vigilance.map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
        </>
      )}
      <div className="actions">
        {offre.url_candidature && (
          <a
            className="bouton bouton-principal"
            href={offre.url_candidature}
            target="_blank"
            rel="noreferrer"
          >
            Voir l'offre
          </a>
        )}
        {offre.candidature ? (
          <p className="tag">
            Postulé le {new Date(offre.candidature.date_envoi).toLocaleDateString('fr-FR')} (
            {offre.candidature.statut})
          </p>
        ) : (
          <button type="button" className="bouton" onClick={postuler}>
            J'ai postulé
          </button>
        )}
      </div>
    </section>
  )
}

// Adresse, distance, date de publication et source, sur une ligne (les points sont ajoutés en CSS)
function Metadonnees({ offre }: { offre: Offre }) {
  return (
    <p className="meta">
      {offre.adresse && <span>{offre.adresse}</span>}
      {offre.distance_km !== null && (
        <span className="mono">{Math.round(offre.distance_km)} km</span>
      )}
      <span className="mono">
        {new Date(offre.date_publication).toLocaleDateString('fr-FR', {
          day: '2-digit',
          month: '2-digit',
        })}
      </span>
      {offre.source && <span>{offre.source}</span>}
    </p>
  )
}
