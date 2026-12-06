// Qui contacter dans l'entreprise : dirigeants, adresses publiées, adresses trouvées par Hunter ou Prospeo.
// Lire ne coûte rien ; chaque recherche nominative coûte un crédit, d'où un bouton par recherche
import { useEffect, useState } from 'react'
import type { components } from './schema-api'

type DonneesContacts = components['schemas']['Contacts']
type Quotas = components['schemas']['Quotas']
type AdresseCherchee = components['schemas']['AdresseCherchee']
type FormatDomaine = components['schemas']['FormatDomaine']
type Recommandation = components['schemas']['Recommandation']

// Le statut de vérification donné par Hunter, tel qu'il s'affiche
const FIABILITE: Record<string, string> = {
  valid: 'valide',
  accept_all: 'accepte tout (risque de rebond)',
  invalid: 'invalide',
  webmail: 'adresse personnelle',
}

// Le même contrôle que l'API (MOTIF_DOMAINE) : un domaine mal formé n'est pas envoyé
const DOMAINE = /^[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$/

async function lire<T>(url: string): Promise<T> {
  const reponse = await fetch(url)
  const donnees = await reponse.json()
  if (!reponse.ok) {
    throw new Error(donnees.detail)
  }
  return donnees
}

export default function Contacts({
  entrepriseId,
  onChange,
}: {
  entrepriseId: string
  // Relire la fiche : une adresse trouvée devient un destinataire proposé pour l'email
  onChange: () => Promise<void>
}) {
  const [contacts, setContacts] = useState<DonneesContacts | null>(null)
  const [quotas, setQuotas] = useState<Quotas | null>(null)
  // null tant que je n'ai rien saisi : on affiche alors le domaine proposé par l'API
  const [domaineSaisi, setDomaineSaisi] = useState<string | null>(null)
  const [choisi, setChoisi] = useState('')
  const [enCours, setEnCours] = useState<string | null>(null)
  const [erreur, setErreur] = useState<string | null>(null)
  const [bilan, setBilan] = useState<string | null>(null)
  const url = `/api/entreprises/${entrepriseId}/contacts`

  useEffect(() => {
    lire<DonneesContacts>(url)
      .then(setContacts)
      .catch((probleme: Error) => setErreur(probleme.message))
    lire<Quotas>('/api/quotas')
      .then(setQuotas)
      .catch(() => setQuotas({ hunter: null, prospeo: null }))
  }, [url])

  // Une action : la requête, puis les contacts, les crédits et la fiche relus. Générique : chaque action
  // dit quel type de réponse elle attend, et TypeScript vérifie la suite
  async function envoyer<T>(chemin: string, corps: object | null, attente: string) {
    setEnCours(attente)
    setErreur(null)
    setBilan(null)
    try {
      const reponse = await fetch(`${url}/${chemin}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: corps ? JSON.stringify(corps) : null,
      })
      const resultat = await reponse.json()
      if (!reponse.ok) {
        // Une 422 donne une liste d'erreurs, pas un texte
        setErreur(
          typeof resultat.detail === 'string' ? resultat.detail : "Requête refusée par l'API.",
        )
        return null
      }
      setContacts(await lire<DonneesContacts>(url))
      setQuotas(await lire<Quotas>('/api/quotas'))
      await onChange()
      return resultat as T
    } catch {
      setErreur("L'API ne répond pas.")
      return null
    } finally {
      setEnCours(null)
    }
  }

  if (!contacts) {
    return erreur ? (
      <p role="alert" className="alerte">
        {erreur}
      </p>
    ) : (
      <p className="meta">Chargement des contacts.</p>
    )
  }

  const domaine = (domaineSaisi ?? contacts.domaine ?? '').trim().toLowerCase()
  const personne = contacts.dirigeants.find((p) => `${p.prenom} ${p.nom}` === choisi)
  const occupe = enCours !== null
  const hunter = quotas?.hunter
  const prospeo = quotas?.prospeo
  const sansService = quotas !== null && !hunter && !prospeo
  // Comme l'API : Hunter tant qu'il lui reste des recherches, sinon Prospeo
  const fournisseur = hunter && hunter.recherches > 0 ? 'Hunter' : prospeo ? 'Prospeo' : 'Hunter'

  async function chercherPersonne() {
    if (!personne) return
    const corps = { domaine, prenom: personne.prenom, nom: personne.nom }
    const resultat = await envoyer<AdresseCherchee>(
      'personne',
      corps,
      `Recherche de ${choisi} sur ${domaine}.`,
    )
    if (resultat) {
      setBilan(
        resultat.adresse
          ? `${resultat.fournisseur} a trouvé ${resultat.adresse}.`
          : `${resultat.fournisseur} n'a rien trouvé (aucun crédit consommé).`,
      )
    }
  }

  async function chercherDomaine() {
    const resultat = await envoyer<FormatDomaine>(
      'domaine',
      { domaine },
      `Recherche sur ${domaine}.`,
    )
    if (resultat) {
      const nombre = `${resultat.adresses} adresse${resultat.adresses > 1 ? 's' : ''}`
      setBilan(
        `${nombre} sur ${domaine}` +
          (resultat.format ? `, format : ${resultat.format}@${domaine}.` : '.'),
      )
    }
  }

  async function deduire() {
    if (!personne) return
    const corps = { domaine, prenom: personne.prenom, nom: personne.nom }
    const resultat = await envoyer<AdresseCherchee>(
      'deduction',
      corps,
      `Vérification de l'adresse de ${choisi}.`,
    )
    if (resultat?.statut === 'invalid') {
      setErreur(`${resultat.adresse} : adresse invalide, ne l'utilise pas.`)
    } else if (resultat) {
      setBilan(`${resultat.adresse} : déduite du format, puis vérifiée.`)
    }
  }

  async function recommander() {
    const resultat = await envoyer<Recommandation>(
      'recommandation',
      null,
      'Claude compare les contacts.',
    )
    if (resultat) {
      setBilan(`Claude recommande ${resultat.email}.`)
    }
  }

  return (
    <>
      <h3>Dirigeants</h3>
      <p className="meta">Registre national des entreprises</p>
      {contacts.registre_injoignable ? (
        <p className="meta">Le registre national ne répond pas : réessaie plus tard.</p>
      ) : contacts.dirigeants.length === 0 ? (
        <p className="meta">Aucun dirigeant personne physique trouvé.</p>
      ) : (
        <ul>
          {contacts.dirigeants.map((p) => (
            <li key={`${p.prenom} ${p.nom}`}>
              {p.prenom} {p.nom}, {p.qualite}
            </li>
          ))}
        </ul>
      )}

      <h3>Publiées par l'entreprise</h3>
      <p className="meta">Trouvées par Claude, vérifiées sur la page source</p>
      {contacts.publiees.length === 0 ? (
        <p className="meta">Aucune adresse publiée trouvée.</p>
      ) : (
        <ul>
          {contacts.publiees.map((publiee) => (
            <li key={publiee.adresse}>
              <span className="mono">{publiee.adresse}</span>
              {publiee.usage && ` (${publiee.usage})`},{' '}
              {publiee.verifiee === true
                ? 'vérifiée'
                : publiee.verifiee === false
                  ? 'absente de la page : ne pas utiliser'
                  : 'page inaccessible'}
              {publiee.source && (
                <>
                  {', '}
                  <a href={publiee.source} target="_blank" rel="noreferrer">
                    source
                  </a>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {(contacts.annuaire || contacts.telephone) && (
        <p className="meta">
          {contacts.annuaire && (
            <span>
              <a href={contacts.annuaire} target="_blank" rel="noreferrer">
                Annuaire des entreprises
              </a>
            </span>
          )}
          {contacts.telephone && <span>Tél. {contacts.telephone}</span>}
        </p>
      )}

      <h3>Sur LinkedIn</h3>
      <div className="pieces">
        {contacts.liens_linkedin.map((lien) => (
          <a key={lien.url} className="bouton" href={lien.url} target="_blank" rel="noreferrer">
            {lien.libelle}
          </a>
        ))}
      </div>

      <h3>Adresse d'une personne</h3>
      {/* Les adresses déjà trouvées sont en base : visibles même sans clé, seules les recherches en ont besoin */}
      {contacts.trouvees.length > 0 && (
        <table className="tableau">
          <thead>
            <tr>
              <th>Adresse</th>
              <th>Personne et poste</th>
              <th>Confiance</th>
              <th>Vérification</th>
            </tr>
          </thead>
          <tbody>
            {contacts.trouvees.map((trouvee) => (
              <tr key={trouvee.email}>
                <td className="mono">{trouvee.email}</td>
                <td>{trouvee.poste || 'inconnu'}</td>
                <td className="mono">{trouvee.score}/100</td>
                <td>{FIABILITE[trouvee.statut] ?? 'non vérifiée'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {contacts.recommandation ? (
        <p className="alerte">
          Recommandé : {contacts.recommandation.email}. {contacts.recommandation.raison}
        </p>
      ) : (
        contacts.trouvees.length > 1 && (
          <div className="pieces">
            <button type="button" className="bouton" disabled={occupe} onClick={recommander}>
              Qui contacter en priorité ?
            </button>
          </div>
        )
      )}
      {sansService ? (
        <p className="meta">
          Ajoute HUNTER_API_KEY ou PROSPEO_API_KEY dans .env pour chercher l'adresse d'une personne.
        </p>
      ) : (
        <>
          <div className="actions">
            <input
              className="champ"
              aria-label="Domaine"
              placeholder="exemple.fr"
              value={domaineSaisi ?? contacts.domaine ?? ''}
              onChange={(evenement) => setDomaineSaisi(evenement.target.value)}
            />
            <select
              className="champ"
              aria-label="Chercher l'adresse de"
              value={choisi}
              onChange={(evenement) => setChoisi(evenement.target.value)}
            >
              <option value="">
                {contacts.dirigeants.length ? 'Un dirigeant' : 'Aucun dirigeant connu'}
              </option>
              {contacts.dirigeants.map((p) => (
                <option key={`${p.prenom} ${p.nom}`}>{`${p.prenom} ${p.nom}`}</option>
              ))}
            </select>
            <button
              type="button"
              className="bouton bouton-principal"
              disabled={occupe || !personne || !DOMAINE.test(domaine)}
              onClick={chercherPersonne}
              title={`1 crédit ${fournisseur} si une adresse est trouvée`}
            >
              Cette personne
            </button>
            <button
              type="button"
              className="bouton"
              disabled={occupe || !hunter?.recherches || !DOMAINE.test(domaine)}
              onClick={chercherDomaine}
              title="Toutes les adresses connues et leur format : 1 crédit Hunter"
            >
              Tout le domaine
            </button>
            {contacts.format && (
              <button
                type="button"
                className="bouton"
                disabled={occupe || !personne || !hunter?.verifications || !DOMAINE.test(domaine)}
                onClick={deduire}
                title={`Format « ${contacts.format} » appliqué au nom, puis vérifié : 1 vérification`}
              >
                Déduire
              </button>
            )}
          </div>
          {contacts.format && (
            <p className="meta">
              Format des adresses : {contacts.format}@{domaine || 'domaine'}
            </p>
          )}
          {quotas && (
            <p className="meta">
              <span>Crédits restants ce mois</span>
              {hunter && (
                <span>
                  Hunter : {hunter.recherches} recherches, {hunter.verifications} vérifications
                </span>
              )}
              {prospeo && <span>Prospeo : {prospeo.credits} crédits</span>}
            </p>
          )}
        </>
      )}
      {erreur && (
        <p role="alert" className="alerte">
          {erreur}
        </p>
      )}
      {(enCours ?? bilan) && <output className="alerte">{enCours ?? bilan}</output>}
    </>
  )
}
