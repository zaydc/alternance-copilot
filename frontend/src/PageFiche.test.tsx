import { fireEvent, render, screen } from '@testing-library/react'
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
