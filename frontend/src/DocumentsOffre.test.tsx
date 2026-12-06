import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import DocumentsOffre from './DocumentsOffre'
import { simulerApi } from './simulerApi'

import type { components } from './schema-api'

type LettreRedigee = components['schemas']['LettreRedigee']
type CvAdapte = components['schemas']['CvAdapte']

const LETTRE: LettreRedigee = {
  objet: 'Candidature en alternance',
  paragraphes: ['Votre offre a retenu mon attention.', 'Je serais ravi d’en parler.'],
  date: '2026-12-06T12:00:00+00:00',
  versions: 1,
  pdf: true,
  alerte: null,
}

const CV: CvAdapte = {
  changements: [
    { section: 'Profil', avant: 'Étudiant', apres: 'Étudiant en BUT3', pourquoi: 'Plus précis' },
  ],
  alertes: [],
  conseil: null,
  date: '2026-12-06T12:00:00+00:00',
  versions: 2,
  pdf: true,
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('rien n’est lu avant d’ouvrir un outil, puis la lettre est rédigée', async () => {
  const faux = simulerApi({
    'GET /api/offres/o1/documents': [{ corps: { lettre: null, cv: null } }],
    'POST /api/offres/o1/lettre': [{ status: 201, corps: LETTRE }],
  })

  render(<DocumentsOffre offreId="o1" />)
  // Parcourir les offres ne coûte aucune requête
  expect(faux).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Lettre' }))

  expect(await screen.findByText(/à partir de l'offre et de ton profil/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Rédiger la lettre de motivation' }))

  expect(screen.getByText('Claude rédige la lettre (20 à 40 s).')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Rédiger la lettre de motivation' })).toBeDisabled()
  expect(await screen.findByText('Lettre rédigée.')).toBeInTheDocument()
  expect(screen.getByText('Objet : Candidature en alternance')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Télécharger le PDF' })).toHaveAttribute(
    'href',
    '/api/offres/o1/lettre',
  )
  expect(screen.getByRole('button', { name: 'Regénérer la lettre' })).toBeEnabled()
  // La réponse du POST est la nouvelle lettre : les documents ne sont pas relus
  expect(faux.mock.calls.map(([url]) => url)).toEqual([
    '/api/offres/o1/documents',
    '/api/offres/o1/lettre',
  ])
})

test('lettre de deux pages : l’alerte de l’API remplace le bilan', async () => {
  simulerApi({
    'GET /api/offres/o1/documents': [{ corps: { lettre: null, cv: null } }],
    'POST /api/offres/o1/lettre': [
      { status: 201, corps: { ...LETTRE, alerte: 'La lettre fait plus d’une page.' } },
    ],
  })

  render(<DocumentsOffre offreId="o1" />)
  fireEvent.click(screen.getByRole('button', { name: 'Lettre' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Rédiger la lettre de motivation' }))

  expect(await screen.findByText('La lettre fait plus d’une page.')).toBeInTheDocument()
  expect(screen.queryByText('Lettre rédigée.')).not.toBeInTheDocument()
})

test('CV déjà adapté : ce qui a changé, et un second clic referme l’outil', async () => {
  const faux = simulerApi({ 'GET /api/offres/o1/documents': [{ corps: { lettre: null, cv: CV } }] })

  render(<DocumentsOffre offreId="o1" />)
  fireEvent.click(screen.getByRole('button', { name: 'CV adapté' }))

  expect(await screen.findByRole('deletion')).toHaveTextContent('Étudiant')
  expect(screen.getByRole('insertion')).toHaveTextContent('Étudiant en BUT3')
  expect(screen.getByText('2 versions')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Télécharger le PDF' })).toHaveAttribute(
    'href',
    '/api/offres/o1/cv',
  )
  expect(screen.getByRole('button', { name: 'CV adapté' })).toHaveAttribute('aria-pressed', 'true')

  fireEvent.click(screen.getByRole('button', { name: 'CV adapté' }))
  expect(screen.queryByRole('deletion')).not.toBeInTheDocument()
  // Rouvert : les documents déjà lus servent encore
  fireEvent.click(screen.getByRole('button', { name: 'Lettre' }))
  expect(
    screen.getByRole('button', { name: 'Rédiger la lettre de motivation' }),
  ).toBeInTheDocument()
  expect(faux).toHaveBeenCalledTimes(1)
})

test('CV refusé : le message de l’API, et le bouton revient', async () => {
  simulerApi({
    'GET /api/offres/o1/documents': [{ corps: { lettre: null, cv: null } }],
    'POST /api/offres/o1/cv': [
      { status: 409, corps: { detail: 'Aucun modèle de CV : importe l’export HTML de ton CV.' } },
    ],
  })

  render(<DocumentsOffre offreId="o1" />)
  fireEvent.click(screen.getByRole('button', { name: 'CV adapté' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Adapter mon CV à cette offre' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Aucun modèle de CV')
  expect(screen.getByRole('button', { name: 'Adapter mon CV à cette offre' })).toBeEnabled()
})

test('offre inconnue : le message de l’API', async () => {
  simulerApi({
    'GET /api/offres/o1/documents': [{ status: 404, corps: { detail: 'Offre inconnue.' } }],
  })

  render(<DocumentsOffre offreId="o1" />)
  fireEvent.click(screen.getByRole('button', { name: 'Lettre' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Offre inconnue.')
  const section = screen.getByRole('region', { name: 'Lettre et CV' })
  expect(within(section).queryByRole('button', { name: /lettre de motivation/ })).toBeNull()
})
