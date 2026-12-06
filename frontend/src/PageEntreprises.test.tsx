import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import PageEntreprises from './PageEntreprises'
import { simulerApi } from './simulerApi'

import type { components } from './schema-api'

type Entreprise = components['schemas']['Entreprise']

function entreprise(champs: Partial<Entreprise>): Entreprise {
  return {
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
    ...champs,
  }
}

const ENTREPRISES = [
  entreprise({ id: 'a', nom: 'QANTEV' }),
  entreprise({ id: 'b', nom: 'PETITE', taille: '10-19', effectif_min: 10, ville: 'Paris' }),
  entreprise({ id: 'c', nom: 'ENVOYEE', etat: 'envoyée', preparable: false }),
  entreprise({ id: 'd', nom: 'PRETE', etat: 'prête', preparable: false }),
]

// Les noms des lignes du tableau, dans l'ordre
function noms() {
  return screen
    .getAllByRole('row')
    .slice(1)
    .map((ligne) => within(ligne).getAllByRole('cell')[2].textContent)
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('filtre par effectif, ville, recherche et vue', async () => {
  simulerApi({ 'GET /api/entreprises': [{ corps: ENTREPRISES }] })

  render(<PageEntreprises />, { wrapper: MemoryRouter })

  // Par défaut : 50 salariés et plus, à contacter (ni envoyées ni écartées)
  expect(await screen.findByRole('button', { name: 'À contacter (2)' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  expect(noms()).toEqual(['QANTEV', 'PRETE'])

  fireEvent.change(screen.getByLabelText('Effectif'), { target: { value: '0' } })
  expect(noms()).toEqual(['QANTEV', 'PETITE', 'PRETE'])

  fireEvent.change(screen.getByLabelText('Ville'), { target: { value: 'Paris' } })
  expect(noms()).toEqual(['PETITE'])

  fireEvent.change(screen.getByLabelText('Ville'), { target: { value: '' } })
  fireEvent.click(screen.getByRole('button', { name: 'Contactées (1)' }))
  expect(noms()).toEqual(['ENVOYEE'])

  fireEvent.change(screen.getByLabelText('Rechercher une entreprise'), {
    target: { value: 'zzz' },
  })
  expect(screen.getByText('Aucune entreprise avec ces filtres.')).toBeInTheDocument()
})

test('« Préparer avec Claude » n’envoie que les entreprises préparables', async () => {
  const faux = simulerApi({
    'GET /api/entreprises': [
      { corps: ENTREPRISES },
      {
        corps: [{ ...ENTREPRISES[0], etat: 'en file', preparable: false }, ...ENTREPRISES.slice(1)],
      },
    ],
    'POST /api/entreprises/preparation': [
      { status: 202, corps: { en_cours: null, en_attente: 1, raison_attente: null, terminees: 0 } },
    ],
  })

  render(<PageEntreprises />, { wrapper: MemoryRouter })
  fireEvent.click(await screen.findByLabelText('Choisir QANTEV'))
  fireEvent.click(screen.getByLabelText('Choisir PRETE'))

  expect(screen.getByText('2 sélectionnées')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Préparer avec Claude (1)' }))

  expect(await screen.findByText(/1 en préparation par Claude/)).toBeInTheDocument()
  expect(faux).toHaveBeenCalledWith('/api/entreprises/preparation', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ entreprise_ids: ['a'] }),
  })
  // La liste est relue : QANTEV est en file, et la sélection est vidée
  expect(await screen.findByText('en file')).toBeInTheDocument()
  expect(screen.getByLabelText('Choisir QANTEV')).not.toBeChecked()
})

test('« Tout cocher » puis « Pas pour moi » écarte les lignes visibles', async () => {
  const faux = simulerApi({
    'GET /api/entreprises': [{ corps: ENTREPRISES }],
    'POST /api/entreprises/ecartees': [{ status: 204 }],
  })

  render(<PageEntreprises />, { wrapper: MemoryRouter })
  fireEvent.click(await screen.findByLabelText('Tout cocher'))
  fireEvent.click(screen.getByRole('button', { name: 'Pas pour moi' }))

  expect(await screen.findByText('2 écartées : plus proposées.')).toBeInTheDocument()
  // PETITE (moins de 50 salariés) et ENVOYEE (autre vue) sont cachées : elles ne sont pas écartées
  expect(faux).toHaveBeenCalledWith(
    '/api/entreprises/ecartees',
    expect.objectContaining({ body: JSON.stringify({ entreprise_ids: ['a', 'd'] }) }),
  )
})

test('une sélection sans entreprise préparable désactive « Préparer avec Claude »', async () => {
  simulerApi({ 'GET /api/entreprises': [{ corps: ENTREPRISES }] })

  render(<PageEntreprises />, { wrapper: MemoryRouter })
  fireEvent.click(await screen.findByLabelText('Choisir PRETE'))

  expect(screen.getByRole('button', { name: 'Préparer avec Claude (0)' })).toBeDisabled()
})

test('une ligne cochée puis cachée par un filtre n’est pas concernée', async () => {
  const faux = simulerApi({
    'GET /api/entreprises': [{ corps: ENTREPRISES }],
    'POST /api/entreprises/ecartees': [{ status: 204 }],
  })

  render(<PageEntreprises />, { wrapper: MemoryRouter })
  fireEvent.change(await screen.findByLabelText('Effectif'), { target: { value: '0' } })
  fireEvent.click(screen.getByLabelText('Choisir PETITE'))
  // Retour à 50 salariés et plus : PETITE, cochée, n'est plus affichée
  fireEvent.change(screen.getByLabelText('Effectif'), { target: { value: '50' } })
  fireEvent.click(screen.getByLabelText('Choisir QANTEV'))

  expect(screen.getByText('1 sélectionnée')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Pas pour moi' }))

  expect(await screen.findByText('1 écartée : plus proposée.')).toBeInTheDocument()
  expect(faux).toHaveBeenCalledWith(
    '/api/entreprises/ecartees',
    expect.objectContaining({ body: JSON.stringify({ entreprise_ids: ['a'] }) }),
  )
})
