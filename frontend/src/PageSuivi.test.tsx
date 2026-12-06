import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import PageSuivi from './PageSuivi'

import type { components } from './schema-api'

type CandidatureSuivie = components['schemas']['CandidatureSuivie']

function candidature(champs: Partial<CandidatureSuivie>): CandidatureSuivie {
  return {
    id: 1,
    nom: 'ika',
    canal: 'email',
    destinataire: 'rh@ika.fr',
    statut: 'envoyée',
    nb_relances: 0,
    date_envoi: '2026-12-01T10:00:00+00:00',
    a_relancer: false,
    ...champs,
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('affiche les compteurs et la liste des candidatures', async () => {
  const candidatures = [
    candidature({ id: 1, nom: 'ika', a_relancer: true }),
    candidature({ id: 2, nom: 'Arenametrix', statut: 'relancée', nb_relances: 1 }),
    candidature({ id: 3, nom: 'Cegedim', statut: 'entretien' }),
    candidature({ id: 4, nom: 'Rothschild', statut: 'refus' }),
  ]
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify(candidatures))),
  )

  render(<PageSuivi />)

  // La ligne d'en-tête existe tout de suite : attendre qu'une candidature soit affichée
  await screen.findByText('Rothschild')
  const lignes = screen.getAllByRole('row')
  expect(lignes).toHaveLength(5) // la ligne d'en-tête, puis une par candidature
  expect(lignes[1]).toHaveTextContent('ika')
  expect(lignes[1]).toHaveTextContent('À relancer')
  // Candidatures, en attente de réponse, entretiens, refus, à relancer
  const valeurs = screen.getAllByRole('definition').map((valeur) => valeur.textContent)
  expect(valeurs).toEqual(['4', '2', '1', '1', '1'])
})

test('changer le statut met à jour la ligne et les compteurs', async () => {
  const faux = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(
      new Response(JSON.stringify([candidature({ id: 7, nom: 'ika', a_relancer: true })])),
    )
    .mockResolvedValueOnce(
      new Response(JSON.stringify(candidature({ id: 7, nom: 'ika', statut: 'entretien' }))),
    )
  vi.stubGlobal('fetch', faux)

  render(<PageSuivi />)
  fireEvent.change(await screen.findByLabelText('Statut de ika'), {
    target: { value: 'entretien' },
  })

  // Candidatures, en attente de réponse, entretiens, refus, à relancer
  await waitFor(() => {
    const valeurs = screen.getAllByRole('definition').map((valeur) => valeur.textContent)
    expect(valeurs).toEqual(['1', '0', '1', '0', '0'])
  })
  expect(faux).toHaveBeenLastCalledWith('/api/candidatures/7', {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ statut: 'entretien' }),
  })
})
