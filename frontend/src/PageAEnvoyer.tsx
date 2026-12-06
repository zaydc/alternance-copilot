import { useEffect, useState } from 'react'
import type { components } from './schema-api'

type Dossier = components['schemas']['Dossier']
type Canal = components['schemas']['NouvelleCandidature']['canal']

// Le canal conseillé par l'API, tel qu'il s'affiche
const CANAUX: Record<Dossier['canal'], string> = {
  email: 'Par email',
  site: 'Sur leur site',
  contact: 'Contact à trouver',
}

export default function PageAEnvoyer() {
  const [dossiers, setDossiers] = useState<Dossier[]>([])
  const [erreur, setErreur] = useState<string | null>(null)
  const [charge, setCharge] = useState(false)
  const [choisi, setChoisi] = useState<string | null>(null)
  const [passees, setPassees] = useState<string[]>([])
  const [bilan, setBilan] = useState<string | null>(null)

  useEffect(() => {
    async function charger() {
      const reponse = await fetch('/api/a-envoyer')
      const donnees = await reponse.json()
      if (reponse.ok) {
        setDossiers(donnees)
      } else {
        setErreur(donnees.detail)
      }
      setCharge(true)
    }
    charger().catch(() => setErreur("L'API ne répond pas."))
  }, [])

  // Candidature enregistrée ou entreprise écartée : elle sort de la file, la suivante s'affiche
  function retirer(dossier: Dossier, message: string) {
    setDossiers((actuels) => actuels.filter((x) => x.entreprise_id !== dossier.entreprise_id))
    setBilan(`${dossier.nom} : ${message}`)
  }

  // « J'ai postulé sur leur site », « Je l'ai envoyée », « Invitation envoyée »
  async function enregistrer(dossier: Dossier, canal: Canal, destinataire: string) {
    setErreur(null)
    try {
      const reponse = await fetch(`/api/entreprises/${dossier.entreprise_id}/candidature`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ canal, destinataire }),
      })
      if (reponse.ok) {
        retirer(dossier, 'candidature enregistrée, relance proposée dans 7 jours.')
      } else {
        setErreur((await reponse.json()).detail)
      }
    } catch {
      setErreur("L'API ne répond pas.")
    }
  }

  async function ecarter(dossier: Dossier) {
    setErreur(null)
    try {
      const reponse = await fetch('/api/entreprises/ecartees', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ entreprise_ids: [dossier.entreprise_id] }),
      })
      // 204 : pas de corps à lire
      if (reponse.ok) {
        retirer(dossier, 'écartée, elle ne sera plus proposée.')
      } else {
        setErreur("L'entreprise n'a pas pu être écartée.")
      }
    } catch {
      setErreur("L'API ne répond pas.")
    }
  }

  // « Passer » : la candidature revient en fin de file, la première s'affiche
  function passer(dossier: Dossier) {
    setPassees((actuelles) => [
      ...actuelles.filter((id) => id !== dossier.entreprise_id),
      dossier.entreprise_id,
    ])
    setChoisi(null)
  }

  // Les candidatures passées en fin de file, dans l'ordre où elles ont été passées.
  // indexOf vaut -1 pour les autres : elles restent devant, dans l'ordre de l'API (le tri est stable)
  const file = [...dossiers].sort(
    (a, b) => passees.indexOf(a.entreprise_id) - passees.indexOf(b.entreprise_id),
  )

  // La candidature affichée à droite : celle choisie, ou la première de la file
  const dossierChoisi = file.find((dossier) => dossier.entreprise_id === choisi) ?? file[0]

  return (
    <main className="page">
      <header className="entete">
        <h1>À envoyer</h1>
      </header>
      {erreur && (
        <p role="alert" className="alerte">
          {erreur}
        </p>
      )}
      {bilan && <output className="alerte">{bilan}</output>}
      {charge && dossiers.length === 0 && (
        <p className="alerte">
          Rien à envoyer pour l'instant : aucune candidature préparée par Claude.
        </p>
      )}
      <div className="liste-detail">
        <div className="liste">
          {file.map((dossier) => (
            <CarteDossier
              key={dossier.entreprise_id}
              dossier={dossier}
              choisi={dossier === dossierChoisi}
              onChoisir={() => setChoisi(dossier.entreprise_id)}
            />
          ))}
        </div>
        {dossierChoisi && (
          <DetailDossier
            key={dossierChoisi.entreprise_id}
            dossier={dossierChoisi}
            onEnregistrer={(canal, destinataire) => enregistrer(dossierChoisi, canal, destinataire)}
            onPasser={() => passer(dossierChoisi)}
            onEcarter={() => ecarter(dossierChoisi)}
          />
        )}
      </div>
    </main>
  )
}

function CarteDossier({
  dossier,
  choisi,
  onChoisir,
}: {
  dossier: Dossier
  choisi: boolean
  onChoisir: () => void
}) {
  return (
    <article className={choisi ? 'carte carte-choisie' : 'carte'}>
      <div className="carte-haut">
        <p className="entreprise">{dossier.ville ?? 'Ville inconnue'}</p>
        <span className="tag">{CANAUX[dossier.canal]}</span>
      </div>
      <h2 className="carte-titre">
        <button type="button" aria-current={choisi} onClick={onChoisir}>
          {dossier.nom}
        </button>
      </h2>
      <Metadonnees dossier={dossier} />
    </article>
  )
}

function DetailDossier({
  dossier,
  onEnregistrer,
  onPasser,
  onEcarter,
}: {
  dossier: Dossier
  onEnregistrer: (canal: Canal, destinataire: string) => void
  onPasser: () => void
  onEcarter: () => void
}) {
  const [copie, setCopie] = useState(false)
  // Une adresse sûre est choisie d'office ; sinon c'est à moi de choisir ou de saisir
  const [destinataire, setDestinataire] = useState(
    dossier.adresses[0]?.sure ? dossier.adresses[0].adresse : '',
  )
  const [personne, setPersonne] = useState('')
  const site = dossier.page_carrieres ?? dossier.site_web
  // Le message dépend du destinataire : salutation nominative, mention RGPD (préparés par l'API)
  const adresse = dossier.adresses.find((x) => x.adresse === destinataire)
  const texteEmail = adresse?.texte ?? dossier.texte

  async function copier(contenu: string) {
    await navigator.clipboard.writeText(contenu)
    setCopie(true)
  }

  return (
    <section className="detail" aria-label="Candidature choisie">
      <p className="entreprise">{dossier.secteur ?? 'Secteur inconnu'}</p>
      <h2 className="detail-titre">{dossier.nom}</h2>
      <Metadonnees dossier={dossier} />
      {!dossier.personnalise && (
        <p className="alerte">
          Claude n'a rien trouvé de fiable sur cette entreprise : message générique, à
          personnaliser.
        </p>
      )}
      {dossier.ce_que_fait && (
        <>
          <h3>Ce qu'ils font</h3>
          <p className="justification">{dossier.ce_que_fait}</p>
        </>
      )}
      {dossier.offres_alternance.length > 0 && (
        <>
          <h3>Offres d'alternance sur leur site</h3>
          <ul>
            {dossier.offres_alternance.map((offre) => (
              <li key={offre.url}>
                <a href={offre.url} target="_blank" rel="noreferrer">
                  {offre.titre}
                </a>
              </li>
            ))}
          </ul>
        </>
      )}
      {dossier.canal === 'email' && (
        <>
          <h3>Destinataire</h3>
          <input
            className="champ"
            type="email"
            aria-label="Destinataire"
            list="adresses-proposees"
            placeholder="Choisis ou saisis une adresse"
            value={destinataire}
            onChange={(evenement) => setDestinataire(evenement.target.value)}
          />
          <datalist id="adresses-proposees">
            {dossier.adresses.map((x) => (
              <option key={x.adresse} value={x.adresse}>
                {x.detail}
              </option>
            ))}
          </datalist>
          <p className="meta">
            {adresse
              ? adresse.detail
              : destinataire
                ? 'Adresse saisie à la main'
                : 'Aucune adresse sûre : choisis-en une dans la liste ou saisis-la.'}
          </p>
        </>
      )}
      <h3>Message préparé</h3>
      <div className="brouillon">
        <p className="brouillon-objet">Objet : {dossier.objet}</p>
        <p className="brouillon-corps">{dossier.canal === 'email' ? texteEmail : dossier.corps}</p>
      </div>
      {dossier.canal === 'contact' && dossier.note_linkedin && (
        <>
          <h3>Note d'invitation LinkedIn</h3>
          <div className="brouillon">
            <p className="brouillon-corps">{dossier.note_linkedin}</p>
          </div>
          <button
            type="button"
            className="bouton bouton-copie"
            onClick={() => copier(dossier.note_linkedin ?? '')}
          >
            {copie ? 'Note copiée' : 'Copier la note'}
          </button>
        </>
      )}
      {dossier.sources.length > 0 && (
        <p className="meta">
          <span>Sources</span>
          {dossier.sources.map((source, rang) => (
            <span key={source}>
              <a href={source} target="_blank" rel="noreferrer">
                {rang + 1}
              </a>
            </span>
          ))}
        </p>
      )}
      {dossier.canal !== 'contact' && <PiecesAJoindre dossier={dossier} />}
      <div className="actions">
        {dossier.canal === 'site' && (
          <>
            {site && (
              <a className="bouton" href={site} target="_blank" rel="noreferrer">
                {dossier.page_carrieres ? 'Page carrières' : "Site de l'entreprise"}
              </a>
            )}
            <button type="button" className="bouton" onClick={() => copier(dossier.corps)}>
              {copie ? 'Message copié' : 'Copier le message'}
            </button>
            <button
              type="button"
              className="bouton bouton-principal"
              onClick={() => onEnregistrer('formulaire', 'formulaire du site')}
            >
              J'ai postulé sur leur site
            </button>
          </>
        )}
        {dossier.canal === 'email' && (
          <>
            <button
              type="button"
              className="bouton"
              onClick={() => copier(`Objet : ${dossier.objet}\n\n${texteEmail}`)}
            >
              {copie ? 'Email copié' : "Copier l'email"}
            </button>
            <button
              type="button"
              className="bouton bouton-principal"
              onClick={() => onEnregistrer('email', destinataire.trim())}
              disabled={!destinataire.trim()}
            >
              Je l'ai envoyée
            </button>
          </>
        )}
        {dossier.canal === 'contact' && (
          <>
            {dossier.liens_linkedin.map((lien) => (
              <a key={lien.url} className="bouton" href={lien.url} target="_blank" rel="noreferrer">
                {lien.libelle}
              </a>
            ))}
            <input
              className="champ"
              aria-label="Personne contactée sur LinkedIn"
              placeholder="Personne contactée"
              value={personne}
              onChange={(evenement) => setPersonne(evenement.target.value)}
            />
            <button
              type="button"
              className="bouton bouton-principal"
              onClick={() => onEnregistrer('linkedin', personne.trim())}
              disabled={!personne.trim()}
            >
              Invitation envoyée
            </button>
          </>
        )}
        <div className="actions-secondaires">
          <button type="button" className="bouton" onClick={onPasser}>
            Passer
          </button>
          <button type="button" className="bouton" onClick={onEcarter}>
            Pas pour moi
          </button>
        </div>
      </div>
    </section>
  )
}

// Le CV et la lettre, servis en PDF par l'API : à joindre à l'email ou au formulaire du site.
// `download` : le navigateur enregistre le fichier, sous le nom donné par l'API, au lieu de l'ouvrir
function PiecesAJoindre({ dossier }: { dossier: Dossier }) {
  const url = `/api/entreprises/${dossier.entreprise_id}`
  return (
    <>
      <h3>Pièces à joindre</h3>
      <div className="pieces">
        {dossier.cv && (
          <a className="bouton" href={`${url}/cv`} download>
            {dossier.cv === 'adapte' ? 'CV adapté' : 'Mon CV (pas de CV adapté)'}
          </a>
        )}
        {dossier.lettre && (
          <a className="bouton" href={`${url}/lettre`} download>
            Lettre de motivation
          </a>
        )}
      </div>
      {!dossier.cv && <p className="meta">Aucun CV à joindre : importe ton CV dans Profil.</p>}
    </>
  )
}

// Ville, distance, effectif et catégorie, sur une ligne (les points sont ajoutés en CSS)
function Metadonnees({ dossier }: { dossier: Dossier }) {
  return (
    <p className="meta">
      <span className="mono">{Math.round(dossier.distance_km)} km</span>
      <span>{effectif(dossier.taille)}</span>
      {dossier.categorie && <span>{dossier.categorie}</span>}
    </p>
  )
}

// « 50-99 » → « 50 à 99 salariés »
function effectif(taille: string | null) {
  return taille ? `${taille.replace('-', ' à ')} salariés` : 'effectif inconnu'
}
