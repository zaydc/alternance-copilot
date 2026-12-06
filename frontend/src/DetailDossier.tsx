// Une candidature préparée par Claude, et tout ce qu'il faut pour l'envoyer selon le canal.
// Utilisé par la page À envoyer et par la fiche d'une entreprise
import { useState } from 'react'
import { effectif } from './format'
import type { components } from './schema-api'

type Dossier = components['schemas']['Dossier']
export type Canal = components['schemas']['NouvelleCandidature']['canal']

export function DetailDossier({
  dossier,
  onEnregistrer,
  onPasser,
  onEcarter,
  avecEntete = true,
}: {
  dossier: Dossier
  onEnregistrer: (canal: Canal, destinataire: string) => void
  onPasser?: () => void
  onEcarter: () => void
  // Sur la fiche, le nom et les détails sont déjà en haut de la page
  avecEntete?: boolean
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
      {avecEntete && (
        <>
          <p className="entreprise">{dossier.secteur ?? 'Secteur inconnu'}</p>
          <h2 className="detail-titre">{dossier.nom}</h2>
          <Metadonnees dossier={dossier} />
        </>
      )}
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
          {onPasser && (
            <button type="button" className="bouton" onClick={onPasser}>
              Passer
            </button>
          )}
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
export function Metadonnees({ dossier }: { dossier: Dossier }) {
  return (
    <p className="meta">
      <span className="mono">{Math.round(dossier.distance_km)} km</span>
      <span>{effectif(dossier.taille)}</span>
      {dossier.categorie && <span>{dossier.categorie}</span>}
    </p>
  )
}
