import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { effectif } from './format'
import type { components } from './schema-api'

type Entreprise = components['schemas']['Entreprise']

const EFFECTIFS = [
  { minimum: 0, libelle: 'Tous les effectifs' },
  { minimum: 10, libelle: '10 salariés et plus' },
  { minimum: 50, libelle: '50 salariés et plus' },
  { minimum: 250, libelle: '250 salariés et plus' },
]
const DISTANCES = [5, 10, 15, 20, 30]

// Les vues, avec la règle qui dit si une entreprise y figure
const VUES = {
  'À contacter': (e: Entreprise) => e.etat !== 'envoyée' && e.etat !== 'écartée',
  Prêtes: (e: Entreprise) => e.etat === 'prête',
  Contactées: (e: Entreprise) => e.etat === 'envoyée',
  Écartées: (e: Entreprise) => e.etat === 'écartée',
  Toutes: () => true,
}
type Vue = keyof typeof VUES

// La liste lue auprès de l'API. Hors du composant : elle ne touche pas à l'état, elle renvoie les données
async function lireEntreprises(): Promise<Entreprise[]> {
  const reponse = await fetch('/api/entreprises')
  if (!reponse.ok) {
    throw new Error("La liste des entreprises n'a pas pu être chargée.")
  }
  return reponse.json()
}

export default function PageEntreprises() {
  const [entreprises, setEntreprises] = useState<Entreprise[]>([])
  const [erreur, setErreur] = useState<string | null>(null)
  const [bilan, setBilan] = useState<string | null>(null)
  const [recherche, setRecherche] = useState('')
  const [effectifMin, setEffectifMin] = useState(50)
  const [ville, setVille] = useState('')
  const [distanceMax, setDistanceMax] = useState(30)
  const [vue, setVue] = useState<Vue>('À contacter')
  const [cochees, setCochees] = useState<string[]>([])

  useEffect(() => {
    lireEntreprises()
      .then(setEntreprises)
      .catch(() => setErreur("La liste des entreprises n'a pas pu être chargée."))
  }, [])

  // Les filtres, puis la vue. Rien n'est stocké : tout est recalculé à chaque affichage
  const villes = [...new Set(entreprises.map((e) => e.ville).filter((v) => v !== null))].sort()
  const mot = recherche.trim().toLowerCase()
  const retenues = entreprises.filter(
    (e) =>
      (e.effectif_min ?? 0) >= effectifMin &&
      (!ville || e.ville === ville) &&
      e.distance_km <= distanceMax &&
      e.nom.toLowerCase().includes(mot),
  )
  const liste = retenues.filter(VUES[vue])
  // Seules les lignes visibles comptent : changer de filtre ne fait pas agir sur des lignes cachées
  const choisies = liste.filter((e) => cochees.includes(e.id))
  const aPreparer = choisies.filter((e) => e.preparable)
  const toutCoche = liste.length > 0 && choisies.length === liste.length

  function cocher(id: string, coche: boolean) {
    setCochees((actuelles) => (coche ? [...actuelles, id] : actuelles.filter((x) => x !== id)))
  }

  // « Préparer avec Claude » et « Pas pour moi » : l'action, puis la liste relue pour montrer les nouveaux états
  async function agir(url: string, ids: string[], message: string) {
    setErreur(null)
    try {
      const reponse = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ entreprise_ids: ids }),
      })
      if (!reponse.ok) {
        setErreur((await reponse.json()).detail)
        return
      }
      setBilan(message)
      setCochees([])
      setEntreprises(await lireEntreprises())
    } catch {
      setErreur("L'API ne répond pas.")
    }
  }

  return (
    <main className="page">
      <header className="entete">
        <h1>Entreprises</h1>
        <div className="filtres">
          <input
            className="champ champ-recherche"
            type="search"
            aria-label="Rechercher une entreprise"
            placeholder="Nom de l'entreprise"
            value={recherche}
            onChange={(evenement) => setRecherche(evenement.target.value)}
          />
          <label className="filtre">
            <span>Effectif</span>
            <select
              value={effectifMin}
              onChange={(evenement) => setEffectifMin(Number(evenement.target.value))}
            >
              {EFFECTIFS.map(({ minimum, libelle }) => (
                <option key={minimum} value={minimum}>
                  {libelle}
                </option>
              ))}
            </select>
          </label>
          <label className="filtre">
            <span>Ville</span>
            <select value={ville} onChange={(evenement) => setVille(evenement.target.value)}>
              <option value="">Toutes</option>
              {villes.map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          <label className="filtre">
            <span>Distance</span>
            <select
              value={distanceMax}
              onChange={(evenement) => setDistanceMax(Number(evenement.target.value))}
            >
              {DISTANCES.map((km) => (
                <option key={km} value={km}>
                  {km} km et moins
                </option>
              ))}
            </select>
          </label>
        </div>
      </header>
      {erreur && (
        <p role="alert" className="alerte">
          {erreur}
        </p>
      )}
      {bilan && <output className="alerte">{bilan}</output>}
      <div className="vues">
        {(Object.keys(VUES) as Vue[]).map((nom) => (
          <button key={nom} type="button" aria-pressed={nom === vue} onClick={() => setVue(nom)}>
            {nom} ({retenues.filter(VUES[nom]).length})
          </button>
        ))}
      </div>
      <div className="barre-selection">
        {choisies.length > 0 ? (
          <>
            <span>
              {choisies.length} sélectionnée{choisies.length > 1 ? 's' : ''}
            </span>
            <button
              type="button"
              className="bouton bouton-principal"
              disabled={aPreparer.length === 0}
              onClick={() =>
                agir(
                  '/api/entreprises/preparation',
                  aPreparer.map((e) => e.id),
                  `${aPreparer.length} en préparation par Claude (≈ 1 min 30 chacune) : l'avancement est dans À envoyer.`,
                )
              }
            >
              Préparer avec Claude ({aPreparer.length})
            </button>
            <button
              type="button"
              className="bouton"
              onClick={() =>
                agir(
                  '/api/entreprises/ecartees',
                  choisies.map((e) => e.id),
                  `${choisies.length} écartée${choisies.length > 1 ? 's' : ''} : plus proposée${choisies.length > 1 ? 's' : ''}.`,
                )
              }
            >
              Pas pour moi
            </button>
          </>
        ) : (
          <span className="meta">
            {liste.length} entreprise{liste.length > 1 ? 's' : ''} : coche des lignes pour les faire
            préparer par Claude.
          </span>
        )}
      </div>
      {entreprises.length > 0 && liste.length === 0 && (
        <p className="alerte">Aucune entreprise avec ces filtres.</p>
      )}
      {liste.length > 0 && (
        <div className="cadre-tableau">
          <table className="tableau">
            <thead>
              <tr>
                <th>
                  <input
                    type="checkbox"
                    aria-label="Tout cocher"
                    checked={toutCoche}
                    onChange={(evenement) =>
                      setCochees(evenement.target.checked ? liste.map((e) => e.id) : [])
                    }
                  />
                </th>
                <th>État</th>
                <th>Entreprise</th>
                <th>Ville</th>
                <th>Distance</th>
                <th>Effectif</th>
                <th>Catégorie</th>
                <th>Secteur</th>
              </tr>
            </thead>
            <tbody>
              {liste.map((e) => (
                <tr key={e.id}>
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`Choisir ${e.nom}`}
                      checked={cochees.includes(e.id)}
                      onChange={(evenement) => cocher(e.id, evenement.target.checked)}
                    />
                  </td>
                  <td>{e.etat !== 'nouvelle' && <span className="tag">{e.etat}</span>}</td>
                  <td>
                    <Link to={`/entreprises/${e.id}`}>{e.nom}</Link>
                  </td>
                  <td>{e.ville}</td>
                  <td className="mono sans-retour">{e.distance_km.toFixed(1)} km</td>
                  <td className="sans-retour">{effectif(e.taille)}</td>
                  <td>{e.categorie}</td>
                  <td>{e.secteur}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </main>
  )
}
