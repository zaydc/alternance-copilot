// Ce qui tourne tout seul : la tâche du matin et son dernier passage, et « Collecter maintenant »
import { useEffect, useState } from 'react'
import type { components } from './schema-api'

type EtatAutomatisation = components['schemas']['EtatAutomatisation']
type Execution = components['schemas']['Execution']
type BilanCollecte = components['schemas']['BilanCollecte']

// D'où vient le passage (colonne origine de la table executions)
const ORIGINES: Record<string, string> = {
  planifiée: 'de la tâche du matin',
  application: "à l'ouverture de l'application",
  manuelle: 'lancé à la main',
}

async function lireEtat(): Promise<EtatAutomatisation> {
  const reponse = await fetch('/api/automatisation')
  if (!reponse.ok) {
    throw new Error((await reponse.json()).detail)
  }
  return reponse.json()
}

// « 06/12/2026 à 07:02 »
function dateHeure(iso: string) {
  const date = new Date(iso)
  const heure = date.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
  return `${date.toLocaleDateString('fr-FR')} à ${heure}`
}

// « 1 nouvelle offre », « 12 nouvelles offres »
function compter(nombre: number, singulier: string, pluriel: string) {
  return `${nombre} ${nombre > 1 ? pluriel : singulier}`
}

function resumeExecution(execution: Execution) {
  const origine = ORIGINES[execution.origine] ?? `(${execution.origine})`
  const parties = [
    compter(execution.nouvelles_offres ?? 0, 'nouvelle offre', 'nouvelles offres'),
    execution.offres_notees === null
      ? 'pas de notation'
      : compter(execution.offres_notees, 'offre notée', 'offres notées'),
  ]
  if (execution.entreprises_preparees !== null) {
    parties.push(
      compter(execution.entreprises_preparees, 'candidature préparée', 'candidatures préparées'),
    )
  }
  return `Dernier passage ${origine}, le ${dateHeure(execution.date)} : ${parties.join(', ')}.`
}

function resumeCollecte(bilan: BilanCollecte) {
  const nouvelles = compter(bilan.nouvelles_offres, 'nouvelle', 'nouvelles')
  return (
    `Collecte terminée : ${bilan.offres} offres, dont ${bilan.offres_sites} des sites d'emploi ` +
    `(${nouvelles}), et ${bilan.entreprises} entreprises (${bilan.nouvelles_entreprises} nouvelles).`
  )
}

export default function Automatisation() {
  const [etat, setEtat] = useState<EtatAutomatisation | null>(null)
  const [enCours, setEnCours] = useState(false)
  const [bilan, setBilan] = useState<BilanCollecte | null>(null)
  const [erreur, setErreur] = useState<string | null>(null)

  useEffect(() => {
    lireEtat()
      .then(setEtat)
      .catch(() => setErreur("L'API ne répond pas."))
  }, [])

  // La requête attend la fin de la collecte (≈ 2 min 30), comme « Noter » sur la page Offres
  async function collecter() {
    setEnCours(true)
    setErreur(null)
    setBilan(null)
    try {
      const reponse = await fetch('/api/collecte', { method: 'POST' })
      const corps = await reponse.json()
      if (!reponse.ok) {
        setErreur(corps.detail)
        return
      }
      setBilan(corps)
      // La date de la dernière collecte vient de changer
      setEtat(await lireEtat())
    } catch {
      setErreur("L'API ne répond pas.")
    } finally {
      setEnCours(false)
    }
  }

  const execution = etat?.derniere_execution

  return (
    <section className="detail" aria-label="Automatisation">
      <h2 className="detail-titre">Automatisation</h2>
      {etat && (
        <>
          <p className="meta">
            {etat.tache_active
              ? `Tâche du matin active : chaque jour, la collecte des offres ; le ${etat.jours_notation.join(', ')}, leur notation par Claude ; les relances par email rédigées d'avance ; et Claude prépare de quoi revenir à ${etat.stock_cible} candidatures prêtes.`
              : 'Tâche du matin inactive : double-clique sur « Activer la collecte automatique.bat », à la racine du projet.'}
          </p>
          <p className="meta">
            Plafond : {etat.preparations_max_jour} préparations par jour, pour ménager le quota
            Claude ({etat.preparations_du_jour} aujourd'hui).
          </p>
          {execution && <p className="meta">{resumeExecution(execution)}</p>}
          {execution?.erreur && <p className="alerte">{execution.erreur.slice(0, 200)}</p>}
          <p className="meta">
            Dernière collecte :{' '}
            {etat.derniere_collecte ? dateHeure(etat.derniere_collecte) : 'jamais'}
          </p>
        </>
      )}
      {erreur && (
        <p role="alert" className="alerte">
          {erreur}
        </p>
      )}
      {enCours && (
        <output className="alerte">
          Interrogation des sources d'offres (environ 2 min 30, sans quota Claude).
        </output>
      )}
      {bilan && <output className="alerte">{resumeCollecte(bilan)}</output>}
      {bilan?.avertissement && <p className="alerte">{bilan.avertissement}</p>}
      <div className="actions">
        <button
          type="button"
          className="bouton bouton-principal"
          disabled={enCours || !etat}
          onClick={collecter}
        >
          Collecter maintenant
        </button>
      </div>
    </section>
  )
}
