import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { DetailDossier, type Canal } from './DetailDossier'
import { effectif } from './format'
import Outils from './Outils'
import type { components } from './schema-api'

type Fiche = components['schemas']['Fiche']

// La fiche lue auprès de l'API : les données, ou le message d'erreur de l'API (404 : entreprise inconnue)
async function lireFiche(entrepriseId: string): Promise<Fiche> {
  const reponse = await fetch(`/api/entreprises/${entrepriseId}`)
  const donnees = await reponse.json()
  if (!reponse.ok) {
    throw new Error(donnees.detail)
  }
  return donnees
}

export default function PageFiche() {
  // L'identifiant vient de l'adresse : /entreprises/:entrepriseId
  const { entrepriseId = '' } = useParams()
  const [fiche, setFiche] = useState<Fiche | null>(null)
  const [erreur, setErreur] = useState<string | null>(null)
  const [bilan, setBilan] = useState<string | null>(null)

  useEffect(() => {
    lireFiche(entrepriseId)
      .then(setFiche)
      .catch((probleme: Error) => setErreur(probleme.message))
  }, [entrepriseId])

  // Toutes les actions de la fiche : l'appel, puis la fiche relue pour montrer le nouvel état
  async function agir(
    url: string,
    methode: 'POST' | 'DELETE',
    corps: object | null,
    message: string,
  ) {
    setErreur(null)
    try {
      const reponse = await fetch(url, {
        method: methode,
        headers: { 'Content-Type': 'application/json' },
        body: corps ? JSON.stringify(corps) : null,
      })
      if (!reponse.ok) {
        setErreur((await reponse.json()).detail)
        return
      }
      setBilan(message)
      await relire()
    } catch {
      setErreur("L'API ne répond pas.")
    }
  }

  async function relire() {
    setFiche(await lireFiche(entrepriseId))
  }

  function enregistrer(canal: Canal, destinataire: string) {
    agir(
      `/api/entreprises/${entrepriseId}/candidature`,
      'POST',
      { canal, destinataire },
      'Candidature enregistrée, relance proposée dans 7 jours.',
    )
  }

  function ecarter() {
    agir(
      '/api/entreprises/ecartees',
      'POST',
      { entreprise_ids: [entrepriseId] },
      'Écartée : elle ne sera plus proposée.',
    )
  }

  const entreprise = fiche?.entreprise
  const enPreparation = entreprise?.etat === 'en file' || entreprise?.etat === 'en préparation'

  return (
    <main className="page fiche">
      <Link to="/entreprises" className="retour">
        Retour à la liste
      </Link>
      {erreur && (
        <p role="alert" className="alerte">
          {erreur}
        </p>
      )}
      {bilan && <output className="alerte">{bilan}</output>}
      {fiche && entreprise && (
        <>
          <header className="entete">
            <div className="entete-titre">
              <h1>{entreprise.nom}</h1>
              {entreprise.etat !== 'nouvelle' && <span className="tag">{entreprise.etat}</span>}
              {entreprise.categorie && <span className="tag">{entreprise.categorie}</span>}
            </div>
            <p className="meta">
              <span>{entreprise.ville ?? 'Ville inconnue'}</span>
              <span className="mono">{entreprise.distance_km.toFixed(1)} km</span>
              <span>{effectif(entreprise.taille)}</span>
              {entreprise.secteur && <span>{entreprise.secteur}</span>}
            </p>
          </header>

          {fiche.candidatures.map((candidature) => (
            <p key={candidature.id} className="alerte">
              Candidature envoyée le {new Date(candidature.date_envoi).toLocaleDateString('fr-FR')}{' '}
              ({candidature.canal} : {candidature.destinataire}), statut : {candidature.statut}.
            </p>
          ))}

          {entreprise.etat === 'écartée' && (
            <div className="alerte alerte-action">
              <span>Écartée : elle n'est plus proposée.</span>
              <button
                type="button"
                className="bouton"
                onClick={() =>
                  agir(
                    `/api/entreprises/ecartees/${entrepriseId}`,
                    'DELETE',
                    null,
                    'Remise dans la liste.',
                  )
                }
              >
                La remettre dans la liste
              </button>
            </div>
          )}

          {enPreparation && (
            <p className="alerte">
              {entreprise.etat === 'en préparation'
                ? 'Claude prépare cette candidature (recherche, email, CV adapté).'
                : "En file d'attente : Claude la préparera après les précédentes."}{' '}
              L'avancement est dans À envoyer.
            </p>
          )}

          {!fiche.dossier && entreprise.preparable && entreprise.etat !== 'écartée' && (
            <section className="detail" aria-label="À préparer">
              {fiche.erreur_preparation && (
                <p role="alert" className="alerte">
                  La préparation a échoué : {fiche.erreur_preparation}
                </p>
              )}
              <p>
                Claude n'a pas encore préparé cette candidature : recherche sur l'entreprise,
                contacts publiés, email et CV adaptés.
              </p>
              <div className="actions">
                <button
                  type="button"
                  className="bouton bouton-principal"
                  onClick={() =>
                    agir(
                      '/api/entreprises/preparation',
                      'POST',
                      { entreprise_ids: [entrepriseId] },
                      'En préparation par Claude (≈ 1 min 30).',
                    )
                  }
                >
                  Préparer avec Claude
                </button>
                <button type="button" className="bouton" onClick={ecarter}>
                  Pas pour moi
                </button>
              </div>
            </section>
          )}

          {fiche.dossier && !enPreparation && entreprise.etat !== 'écartée' && (
            <>
              {fiche.candidatures.length > 0 && (
                <h2 className="titre-section">Écrire à un autre contact</h2>
              )}
              {/* La clé change après un envoi ou un nouvel email : le bloc repart de zéro (destinataire vide) */}
              <DetailDossier
                key={`${fiche.candidatures.length}-${fiche.versions_email}`}
                dossier={fiche.dossier}
                onEnregistrer={enregistrer}
                onEcarter={ecarter}
                avecEntete={false}
              />
            </>
          )}

          {fiche.dossier && <Outils fiche={fiche} onTermine={relire} />}
        </>
      )}
    </main>
  )
}
