import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import Automatisation from './Automatisation'
import { simulerApi } from './simulerApi'

import type { components } from './schema-api'

type EtatAutomatisation = components['schemas']['EtatAutomatisation']

// Midi UTC : la même date quel que soit le fuseau de la machine qui lance les tests
const DERNIERE_COLLECTE = '2026-12-06T12:00:00+00:00'

function etat(champs: Partial<EtatAutomatisation> = {}): EtatAutomatisation {
  return {
    tache_active: true,
    jours_notation: ['lundi', 'mercredi', 'vendredi'],
    stock_cible: 10,
    preparations_max_jour: 20,
    preparations_du_jour: 3,
    derniere_collecte: DERNIERE_COLLECTE,
    derniere_execution: {
      date: DERNIERE_COLLECTE,
      origine: 'planifiée',
      nouvelles_offres: 12,
      offres_notees: null,
      entreprises_preparees: 1,
      erreur: null,
    },
    ...champs,
  }
}

const BILAN = {
  offres: 300,
  offres_sites: 120,
  nouvelles_offres: 25,
  entreprises: 90,
  nouvelles_entreprises: 4,
  avertissement: null,
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('la tâche du matin active, et son dernier passage', async () => {
  simulerApi({ 'GET /api/automatisation': [{ corps: etat() }] })

  render(<Automatisation />)

  expect(await screen.findByText(/^Tâche du matin active/)).toHaveTextContent(
    'le lundi, mercredi, vendredi, leur notation par Claude',
  )
  expect(screen.getByText(/Plafond : 20 préparations par jour/)).toHaveTextContent('(3 aujourd')
  // Singulier et pluriel, et « pas de notation » quand elle n'était pas prévue ce jour-là
  expect(
    screen.getByText(/^Dernier passage de la tâche du matin, le 06\/12\/2026 à/),
  ).toHaveTextContent(': 12 nouvelles offres, pas de notation, 1 candidature préparée.')
  expect(screen.getByText(/^Dernière collecte : 06\/12\/2026 à \d\d:\d\d$/)).toBeInTheDocument()
})

test('tâche inactive, jamais lancée : ce qu’il faut faire', async () => {
  simulerApi({
    'GET /api/automatisation': [
      { corps: etat({ tache_active: false, derniere_collecte: null, derniere_execution: null }) },
    ],
  })

  render(<Automatisation />)

  expect(await screen.findByText(/Activer la collecte automatique\.bat/)).toBeInTheDocument()
  expect(screen.getByText('Dernière collecte : jamais')).toBeInTheDocument()
  expect(screen.queryByText(/Dernier passage/)).not.toBeInTheDocument()
})

test('l’erreur du dernier passage est montrée', async () => {
  const execution = { ...etat().derniere_execution!, erreur: 'Notation reportée : limite atteinte' }
  simulerApi({ 'GET /api/automatisation': [{ corps: etat({ derniere_execution: execution }) }] })

  render(<Automatisation />)

  expect(await screen.findByText('Notation reportée : limite atteinte')).toBeInTheDocument()
})

test('collecter maintenant : l’attente, le bilan, puis la nouvelle date', async () => {
  const apres = '2026-12-07T12:00:00+00:00'
  const faux = simulerApi({
    'GET /api/automatisation': [{ corps: etat() }, { corps: etat({ derniere_collecte: apres }) }],
    'POST /api/collecte': [
      { corps: { ...BILAN, avertissement: 'Apec indisponible, le reste est enregistré' } },
    ],
  })

  render(<Automatisation />)
  fireEvent.click(await screen.findByRole('button', { name: 'Collecter maintenant' }))

  expect(screen.getByText(/environ 2 min 30/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Collecter maintenant' })).toBeDisabled()
  expect(await screen.findByText(/^Collecte terminée/)).toHaveTextContent(
    "300 offres, dont 120 des sites d'emploi (25 nouvelles), et 90 entreprises (4 nouvelles).",
  )
  expect(screen.getByText('Apec indisponible, le reste est enregistré')).toBeInTheDocument()
  expect(await screen.findByText(/^Dernière collecte : 07\/12\/2026/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Collecter maintenant' })).toBeEnabled()
  expect(faux).toHaveBeenCalledWith('/api/collecte', { method: 'POST' })
})

test('collecte échouée : le message de l’API, et le bouton revient', async () => {
  simulerApi({
    'GET /api/automatisation': [{ corps: etat() }],
    'POST /api/collecte': [
      { status: 502, corps: { detail: 'Échec de la collecte : Pas de réseau' } },
    ],
  })

  render(<Automatisation />)
  fireEvent.click(await screen.findByRole('button', { name: 'Collecter maintenant' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Échec de la collecte : Pas de réseau')
  expect(screen.queryByText(/^Collecte terminée/)).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Collecter maintenant' })).toBeEnabled()
})
