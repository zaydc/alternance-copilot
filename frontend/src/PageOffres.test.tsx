import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import PageOffres from './PageOffres'
import { simulerApi } from './simulerApi'

import type { components } from './schema-api'

type Offre = components['schemas']['Offre']

// Une offre complète, avec des valeurs par défaut : chaque test ne précise que ce qui l'intéresse
function offre(champs: Partial<Offre>): Offre {
  return {
    offre_id: 'a',
    titre: 'Développeur',
    entreprise: 'ika',
    adresse: '75 - Paris',
    distance_km: 12,
    url_candidature: 'https://exemple.fr/offre',
    source: 'France Travail',
    date_publication: '2026-12-01T10:00:00Z',
    score: 50,
    score_technique: 50,
    score_niveau: 50,
    score_distance: 50,
    score_rythme: 50,
    justification: null,
    points_forts: [],
    points_vigilance: [],
    candidature: null,
    ...champs,
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test("affiche les offres renvoyées par l'API", async () => {
  const offres = [
    offre({
      offre_id: 'a',
      titre: 'Développeur React',
      score: 75,
      justification: 'Bon profil.',
      points_forts: ['Expérience React'],
    }),
    offre({ offre_id: 'b', titre: 'Développeur web', entreprise: '', score: 40 }),
  ]
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(offres))))

  render(<PageOffres />)

  const cartes = await screen.findAllByRole('article')
  expect(cartes).toHaveLength(2)
  expect(cartes[0]).toHaveTextContent('Développeur React')
  expect(cartes[0]).toHaveTextContent('75/100')
  expect(cartes[1]).toHaveTextContent('Entreprise non communiquée')
  // La première offre est choisie d'office : son détail s'affiche à droite
  const detail = screen.getByRole('region', { name: "Détail de l'offre" })
  expect(detail).toHaveTextContent('Bon profil.')
  expect(detail).toHaveTextContent('Expérience React')
})

test("affiche le détail de l'offre choisie", async () => {
  const offres = [
    offre({ offre_id: 'a', titre: 'Développeur React', justification: 'Bon profil.' }),
    offre({ offre_id: 'b', titre: 'Développeur web', justification: 'Trop loin.' }),
  ]
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify(offres))),
  )

  render(<PageOffres />)
  fireEvent.click(await screen.findByRole('button', { name: 'Développeur web' }))

  const detail = screen.getByRole('region', { name: "Détail de l'offre" })
  expect(detail).toHaveTextContent('Trop loin.')
  expect(detail).not.toHaveTextContent('Bon profil.')
})

test("affiche le message de l'API quand il n'y a pas de profil", async () => {
  const erreur = { detail: 'Aucun profil : importe ton CV depuis la page Profil.' }
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(new Response(JSON.stringify(erreur), { status: 409 })),
  )

  render(<PageOffres />)

  expect(await screen.findByRole('alert')).toHaveTextContent('importe ton CV')
})

test('recharge les offres quand on change la période', async () => {
  const faux = vi.fn<typeof fetch>(() => Promise.resolve(new Response('[]')))
  vi.stubGlobal('fetch', faux)

  render(<PageOffres />)
  fireEvent.change(screen.getByLabelText('Publiées depuis'), { target: { value: '3' } })

  await waitFor(() => expect(faux).toHaveBeenLastCalledWith('/api/offres?jours=3'))
  expect(faux).toHaveBeenCalledWith('/api/offres?jours=14')
})

test("« J'ai postulé » enregistre la candidature et affiche sa date", async () => {
  const candidature = { id: 1, statut: 'envoyée', date_envoi: '2026-12-05T10:00:00+00:00' }
  const faux = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(new Response(JSON.stringify([offre({ offre_id: 'a' })])))
    .mockResolvedValueOnce(new Response(JSON.stringify(candidature), { status: 201 }))
  vi.stubGlobal('fetch', faux)

  render(<PageOffres />)
  fireEvent.click(await screen.findByRole('button', { name: "J'ai postulé" }))

  expect(await screen.findByText('Postulé le 05/12/2026 (envoyée)')).toBeInTheDocument()
  expect(faux).toHaveBeenLastCalledWith('/api/offres/a/candidature', { method: 'POST' })
})

test('les filtres masquent les offres postulées et les scores trop bas', async () => {
  const candidature = { id: 1, statut: 'envoyée', date_envoi: '2026-12-05T10:00:00+00:00' }
  const offres = [
    offre({ offre_id: 'a', titre: 'Offre postulée', score: 80, candidature }),
    offre({ offre_id: 'b', titre: 'Offre trop faible', score: 30 }),
    offre({ offre_id: 'c', titre: 'Offre retenue', score: 70 }),
  ]
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify(offres))),
  )

  render(<PageOffres />)
  expect(await screen.findAllByRole('article')).toHaveLength(3)

  fireEvent.click(screen.getByLabelText('Masquer les offres postulées'))
  fireEvent.change(screen.getByLabelText('Score minimum'), { target: { value: '40' } })

  const cartes = screen.getAllByRole('article')
  expect(cartes).toHaveLength(1)
  expect(cartes[0]).toHaveTextContent('Offre retenue')
})

test('« Noter » lance la notation puis recharge les offres', async () => {
  const faux = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(new Response('[]'))
    .mockResolvedValueOnce(new Response(JSON.stringify({ notees: 1 })))
    .mockResolvedValueOnce(new Response(JSON.stringify([offre({ titre: 'Offre notée' })])))
  vi.stubGlobal('fetch', faux)

  render(<PageOffres />)
  fireEvent.click(await screen.findByRole('button', { name: 'Noter les nouvelles offres' }))

  expect(await screen.findByText('1 offre notée.')).toBeInTheDocument()
  expect(await screen.findByRole('article')).toHaveTextContent('Offre notée')
  expect(faux).toHaveBeenNthCalledWith(2, '/api/offres/notation', { method: 'POST' })
})

test('une autre offre choisie : ses outils repartent de zéro', async () => {
  const offres = [
    offre({ offre_id: 'a', titre: 'Développeur React' }),
    offre({ offre_id: 'b', titre: 'Développeur web' }),
  ]
  simulerApi({
    'GET /api/offres?jours=14': [{ corps: offres }],
    'GET /api/offres/a/documents': [{ corps: { lettre: null, cv: null } }],
  })

  render(<PageOffres />)
  fireEvent.click(await screen.findByRole('button', { name: 'Lettre' }))
  expect(
    await screen.findByRole('button', { name: 'Rédiger la lettre de motivation' }),
  ).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Développeur web' }))

  // L'outil ouvert pour l'offre a n'est pas resté ouvert sur l'offre b
  expect(screen.getByRole('button', { name: 'Lettre' })).toHaveAttribute('aria-pressed', 'false')
  expect(
    screen.queryByRole('button', { name: 'Rédiger la lettre de motivation' }),
  ).not.toBeInTheDocument()
})
