import { useEffect, useState } from 'react'

import DocumentsOffre from './DocumentsOffre'
import type { components } from './schema-api'

type Offre = components['schemas']['Offre']
type Candidature = components['schemas']['Candidature']

export default function PageOffres() {
  const [offres, setOffres] = useState<Offre[]>([])
  const [erreur, setErreur] = useState<string | null>(null)
  const [jours, setJours] = useState(14)
  const [choisie, setChoisie] = useState<string | null>(null)
  const [masquerPostulees, setMasquerPostulees] = useState(false)
  const [scoreMin, setScoreMin] = useState(0)
  const [notationEnCours, setNotationEnCours] = useState(false)
  const [bilan, setBilan] = useState<string | null>(null)
  const [rechargement, setRechargement] = useState(0)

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
  }, [jours, rechargement])

  function marquerPostulee(offreId: string, candidature: Candidature) {
    setOffres(
      offres.map((offre) => (offre.offre_id === offreId ? { ...offre, candidature } : offre)),
    )
  }

  async function noter() {
    setNotationEnCours(true)
    setBilan(null)
    setErreur(null)
    try {
      const reponse = await fetch('/api/offres/notation', { method: 'POST' })
      const donnees = await reponse.json()
      if (reponse.ok) {
        setBilan(bilanNotation(donnees.notees))
        setRechargement(rechargement + 1)
      } else {
        setErreur(donnees.detail)
      }
    } catch {
      setErreur("L'API ne répond pas.")
    } finally {
      setNotationEnCours(false)
    }
  }

  // L'offre affichée à droite : celle choisie, ou la première si elle n'est pas (plus) dans la liste
  // Calculée à chaque affichage à partir des offres et des filtres : pas besoin d'un état de plus
  const visibles = offres.filter(
    (offre) => offre.score >= scoreMin && !(masquerPostulees && offre.candidature),
  )

  // L'offre affichée à droite : celle choisie, ou la première si elle n'est pas (plus) dans la liste
  const offreChoisie = visibles.find((offre) => offre.offre_id === choisie) ?? visibles[0]

  return (
    <main className="page">
      <header className="entete">
        <div className="entete-titre">
          <h1>Offres</h1>
          <button
            type="button"
            className="bouton bouton-principal"
            onClick={noter}
            disabled={notationEnCours}
          >
            {notationEnCours ? 'Notation en cours' : 'Noter les nouvelles offres'}
          </button>
        </div>
        <div className="filtres">
          <label className="filtre">
            <input
              type="checkbox"
              checked={masquerPostulees}
              onChange={(evenement) => setMasquerPostulees(evenement.target.checked)}
            />
            <span>Masquer les offres postulées</span>
          </label>
          <label className="filtre">
            <span>Score minimum</span>
            <select
              value={scoreMin}
              onChange={(evenement) => setScoreMin(Number(evenement.target.value))}
            >
              <option value={0}>Tous</option>
              <option value={40}>40 et plus</option>
              <option value={60}>60 et plus</option>
            </select>
          </label>
          <label className="filtre">
            <span>Publiées depuis</span>
            <select
              value={jours}
              onChange={(evenement) => setJours(Number(evenement.target.value))}
            >
              <option value={3}>3 jours</option>
              <option value={7}>1 semaine</option>
              <option value={14}>2 semaines</option>
            </select>
          </label>
        </div>
      </header>
      {erreur && (
        <p role="alert" className="alerte">
          {erreur}
        </p>
      )}
      {notationEnCours && (
        <output className="alerte">
          Claude note les nouvelles offres : environ 1 min 30 par lot de 10.
        </output>
      )}
      {bilan && <output className="alerte">{bilan}</output>}
      {offres.length > 0 && visibles.length === 0 && (
        <p className="alerte">Aucune offre ne correspond à ces filtres.</p>
      )}
      <div className="liste-detail">
        <div className="liste">
          {visibles.map((offre) => (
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
      {/* key : une autre offre choisie, les outils repartent de zéro (fermés, documents à relire) */}
      <DocumentsOffre key={offre.offre_id} offreId={offre.offre_id} />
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

function bilanNotation(notees: number) {
  if (notees === 0) {
    return 'Aucune nouvelle offre à noter.'
  }
  return notees === 1 ? '1 offre notée.' : `${notees} offres notées.`
}
