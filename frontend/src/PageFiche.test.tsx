import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import { dossier } from './fabriques'
import PageFiche from './PageFiche'
import { simulerApi } from './simulerApi'

import type { components } from './schema-api'

type Fiche = components['schemas']['Fiche']
type Entreprise = components['schemas']['Entreprise']

function fiche(entreprise: Partial<Entreprise>, champs: Partial<Fiche> = {}): Fiche {
  return {
    entreprise: {
      id: 'a',
      nom: 'QANTEV',
      ville: 'Saint-Mande',
      distance_km: 15.9,
      taille: '50-99',
      effectif_min: 50,
      categorie: 'PME',
      secteur: 'Édition de logiciels',
      etat: 'nouvelle',
      preparable: true,
      ...entreprise,
    },
    erreur_preparation: null,
    candidatures: [],
    dossier: null,
    versions_email: 0,
    lettre_redigee: null,
    cv_adapte: null,
    ...champs,
  }
}

// La fiche s'ouvre à l'adresse /entreprises/a : l'identifiant vient de l'adresse
function afficher() {
  render(
    <MemoryRouter initialEntries={['/entreprises/a']}>
      <Routes>
        <Route path="/entreprises/:entrepriseId" element={<PageFiche />} />
      </Routes>
    </MemoryRouter>,
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('pas encore préparée : « Préparer avec Claude » la met en file', async () => {
  const faux = simulerApi({
    'GET /api/entreprises/a': [
      { corps: fiche({}) },
      { corps: fiche({ etat: 'en file', preparable: false }) },
    ],
    'POST /api/entreprises/preparation': [
      { status: 202, corps: { en_cours: null, en_attente: 1, raison_attente: null, terminees: 0 } },
    ],
  })

  afficher()
  expect(await screen.findByRole('heading', { level: 1, name: 'QANTEV' })).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Préparer avec Claude' }))

  expect(await screen.findByText(/En file d'attente/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Préparer avec Claude' })).not.toBeInTheDocument()
  expect(faux).toHaveBeenCalledWith(
    '/api/entreprises/preparation',
    expect.objectContaining({ body: JSON.stringify({ entreprise_ids: ['a'] }) }),
  )
})

test('préparation en échec : la raison est affichée', async () => {
  simulerApi({
    'GET /api/entreprises/a': [
      { corps: fiche({ etat: 'échec' }, { erreur_preparation: 'Claude : réponse invalide' }) },
    ],
  })

  afficher()

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'La préparation a échoué : Claude : réponse invalide',
  )
})

test('écartée : « La remettre dans la liste »', async () => {
  const faux = simulerApi({
    'GET /api/entreprises/a': [{ corps: fiche({ etat: 'écartée' }) }, { corps: fiche({}) }],
    'DELETE /api/entreprises/ecartees/a': [{ status: 204 }],
  })

  afficher()
  expect(await screen.findByText("Écartée : elle n'est plus proposée.")).toBeInTheDocument()
  // Écartée : on ne propose pas de la préparer tant qu'elle n'est pas remise dans la liste
  expect(screen.queryByRole('button', { name: 'Préparer avec Claude' })).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'La remettre dans la liste' }))

  expect(await screen.findByText('Remise dans la liste.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Préparer avec Claude' })).toBeInTheDocument()
  expect(faux).toHaveBeenCalledWith(
    '/api/entreprises/ecartees/a',
    expect.objectContaining({ method: 'DELETE' }),
  )
})

test('déjà contactée : rappel de la candidature, et de quoi écrire à un autre contact', async () => {
  const envoyee = {
    id: 1,
    canal: 'formulaire',
    destinataire: 'formulaire du site',
    statut: 'envoyée',
    date_envoi: '2026-12-06T10:00:00+00:00',
  }
  const faux = simulerApi({
    'GET /api/entreprises/a': [
      {
        corps: fiche(
          { etat: 'envoyée', preparable: false },
          { candidatures: [envoyee], dossier: dossier({}) },
        ),
      },
    ],
    'POST /api/entreprises/a/candidature': [{ status: 201, corps: {} }],
  })

  afficher()

  expect(
    await screen.findByText(
      'Candidature envoyée le 06/12/2026 (formulaire : formulaire du site), statut : envoyée.',
    ),
  ).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'Écrire à un autre contact' })).toBeInTheDocument()
  // Hors de la file À envoyer, « Passer » n'a pas de sens
  expect(screen.queryByRole('button', { name: 'Passer' })).not.toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: "J'ai postulé sur leur site" }))

  expect(await screen.findByText(/Candidature enregistrée/)).toBeInTheDocument()
  expect(faux).toHaveBeenCalledWith(
    '/api/entreprises/a/candidature',
    expect.objectContaining({
      body: JSON.stringify({ canal: 'formulaire', destinataire: 'formulaire du site' }),
    }),
  )
})

test('entreprise inconnue : le message de l’API', async () => {
  simulerApi({
    'GET /api/entreprises/a': [{ status: 404, corps: { detail: 'Entreprise inconnue.' } }],
  })

  afficher()

  expect(await screen.findByRole('alert')).toHaveTextContent('Entreprise inconnue.')
})

// Une entreprise prête : Claude a rédigé l'email, les outils sont proposés
const PRETE = { etat: 'prête', preparable: false } as const

test('Lettre : rédigée par Claude, puis affichée avec son PDF', async () => {
  const lettre = {
    objet: 'Candidature en alternance',
    paragraphes: ['Premier paragraphe.', 'Second paragraphe.'],
    date: '2026-12-06T10:00:00+00:00',
    versions: 1,
    pdf: true,
  }
  const faux = simulerApi({
    'GET /api/entreprises/a': [
      { corps: fiche(PRETE, { dossier: dossier({}), versions_email: 1 }) },
      { corps: fiche(PRETE, { dossier: dossier({}), versions_email: 1, lettre_redigee: lettre }) },
    ],
    'POST /api/entreprises/a/lettre': [{ status: 201, corps: { ...lettre, alerte: null } }],
  })

  afficher()
  fireEvent.click(await screen.findByRole('button', { name: 'Lettre' }))
  fireEvent.click(screen.getByRole('button', { name: 'Rédiger la lettre de motivation' }))

  // Pendant que Claude rédige : le message d'attente, et le bouton désactivé (pas de double clic)
  expect(screen.getByText('Claude rédige la lettre (20 à 40 s).')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Rédiger la lettre de motivation' })).toBeDisabled()

  expect(await screen.findByText('Lettre rédigée.')).toBeInTheDocument()
  expect(screen.getByText('Second paragraphe.')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Télécharger le PDF' })).toHaveAttribute(
    'href',
    '/api/entreprises/a/lettre',
  )
  expect(screen.getByRole('button', { name: 'Regénérer la lettre' })).toBeEnabled()
  expect(faux).toHaveBeenCalledWith('/api/entreprises/a/lettre', { method: 'POST' })
})

test('Lettre de deux pages : l’alerte de l’API remplace le bilan', async () => {
  const lettre = {
    objet: 'Candidature',
    paragraphes: ['Un.'],
    date: '2026-12-06T10:00:00+00:00',
    versions: 2,
    pdf: true,
  }
  simulerApi({
    'GET /api/entreprises/a': [
      { corps: fiche(PRETE, { dossier: dossier({}), versions_email: 1, lettre_redigee: lettre }) },
    ],
    'POST /api/entreprises/a/lettre': [
      { status: 201, corps: { ...lettre, alerte: 'La lettre fait plus d’une page.' } },
    ],
  })

  afficher()
  fireEvent.click(await screen.findByRole('button', { name: 'Lettre' }))
  expect(screen.getByText('2 versions')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Regénérer la lettre' }))

  expect(await screen.findByText('La lettre fait plus d’une page.')).toBeInTheDocument()
})

test('CV adapté : ce qui a changé, les alertes, et un PDF supprimé', async () => {
  const cv = {
    changements: [
      { section: 'Profil', avant: 'Étudiant', apres: 'Étudiant en BUT3', pourquoi: 'Plus précis' },
    ],
    alertes: ['Liste « Compétences » : modification annulée (manque de place).'],
    conseil: 'Mets le projet React en premier.',
    date: '2026-12-06T10:00:00+00:00',
    versions: 1,
    pdf: false,
  }
  simulerApi({
    'GET /api/entreprises/a': [
      { corps: fiche(PRETE, { dossier: dossier({}), versions_email: 1, cv_adapte: cv }) },
    ],
  })

  afficher()
  fireEvent.click(await screen.findByRole('button', { name: 'CV adapté' }))

  const changements = screen.getByRole('list')
  expect(within(changements).getByRole('deletion')).toHaveTextContent('Étudiant')
  expect(within(changements).getByRole('insertion')).toHaveTextContent('Étudiant en BUT3')
  expect(screen.getByText(cv.alertes[0])).toBeInTheDocument()
  expect(screen.getByText('Conseil : Mets le projet React en premier.')).toBeInTheDocument()
  expect(screen.getByText('Le fichier PDF a été supprimé : regénère le CV.')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Télécharger le PDF' })).not.toBeInTheDocument()
})

test('CV sans modèle : le message de l’API, et le bouton est à nouveau utilisable', async () => {
  simulerApi({
    'GET /api/entreprises/a': [
      { corps: fiche(PRETE, { dossier: dossier({}), versions_email: 1 }) },
    ],
    'POST /api/entreprises/a/cv': [
      { status: 409, corps: { detail: 'Aucun modèle de CV : importe-le (page Profil).' } },
    ],
  })

  afficher()
  fireEvent.click(await screen.findByRole('button', { name: 'CV adapté' }))
  fireEvent.click(screen.getByRole('button', { name: 'Adapter mon CV à cette entreprise' }))

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Aucun modèle de CV : importe-le (page Profil).',
  )
  expect(screen.getByRole('button', { name: 'Adapter mon CV à cette entreprise' })).toBeEnabled()
})

test('Refaire l’email : le nouveau message remplace l’ancien, destinataire compris', async () => {
  // Une adresse sûre, choisie d'office ; la nouvelle recherche en trouve une autre
  function parEmail(objet: string, adresse: string) {
    const trouvee = { adresse, sure: true, annuaire: false, detail: 'Publiée', source: null }
    return dossier({
      canal: 'email',
      objet,
      adresses: [{ ...trouvee, texte: 'Madame, Monsieur,' }],
    })
  }
  const ancien = parEmail('Ancien objet', 'rh@ancienne.fr')
  const nouveau = parEmail('Nouvel objet', 'recrutement@nouvelle.fr')
  simulerApi({
    'GET /api/entreprises/a': [
      { corps: fiche(PRETE, { dossier: ancien, versions_email: 1 }) },
      { corps: fiche(PRETE, { dossier: nouveau, versions_email: 2 }) },
    ],
    'POST /api/entreprises/a/email': [{ status: 201, corps: nouveau }],
  })

  afficher()
  expect(await screen.findByLabelText('Destinataire')).toHaveValue('rh@ancienne.fr')
  fireEvent.click(screen.getByRole('button', { name: "Refaire l'email" }))
  fireEvent.click(screen.getByRole('button', { name: "Refaire la recherche et l'email" }))

  expect(await screen.findByText(/Nouvel email rédigé/)).toBeInTheDocument()
  expect(screen.getByText('Objet : Nouvel objet')).toBeInTheDocument()
  expect(screen.getByText('2 versions déjà rédigées')).toBeInTheDocument()
  // Le bloc pour écrire repart de zéro : la nouvelle adresse sûre est choisie d'office
  expect(screen.getByLabelText('Destinataire')).toHaveValue('recrutement@nouvelle.fr')
})

test('pas encore préparée : pas d’outils', async () => {
  simulerApi({ 'GET /api/entreprises/a': [{ corps: fiche({}) }] })

  afficher()

  expect(await screen.findByRole('button', { name: 'Préparer avec Claude' })).toBeInTheDocument()
  expect(screen.queryByRole('region', { name: 'Outils' })).not.toBeInTheDocument()
})

test('ni adresse ni site trouvés : les contacts sont ouverts d’office', async () => {
  const sansDirigeant = {
    dirigeants: [],
    registre_injoignable: false,
    publiees: [],
    trouvees: [],
    recommandation: null,
    domaine: null,
    format: null,
    annuaire: null,
    telephone: null,
    liens_linkedin: [],
  }
  simulerApi({
    'GET /api/entreprises/a': [
      { corps: fiche(PRETE, { dossier: dossier({ canal: 'contact' }), versions_email: 1 }) },
    ],
    'GET /api/entreprises/a/contacts': [{ corps: sansDirigeant }],
    'GET /api/quotas': [{ corps: { hunter: null, prospeo: null } }],
  })

  afficher()

  expect(await screen.findByRole('button', { name: 'Contacts' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  expect(await screen.findByText('Aucun dirigeant personne physique trouvé.')).toBeInTheDocument()
})
