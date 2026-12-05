import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App'

afterEach(() => {
  vi.unstubAllGlobals()
})

test("affiche les offres renvoyées par l'API", async () => {
  const offres = [
    {
      offre_id: 'a',
      titre: 'Développeur React',
      entreprise: 'ika',
      score: 75,
      justification: 'Bon profil.',
    },
    { offre_id: 'b', titre: 'Développeur web', entreprise: '', score: 40, justification: null },
  ]
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(offres))))

  render(<App />)

  const lignes = await screen.findAllByRole('listitem')
  expect(lignes).toHaveLength(2)
  expect(lignes[0]).toHaveTextContent('75 : Développeur React')
  expect(lignes[1]).toHaveTextContent('Entreprise non communiquée')
  expect(lignes[0]).toHaveTextContent('Bon profil.')
})

test("affiche le message de l'API quand il n'y a pas de profil", async () => {
  const erreur = { detail: 'Aucun profil : importe ton CV depuis la page Profil.' }
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(new Response(JSON.stringify(erreur), { status: 409 })),
  )

  render(<App />)

  expect(await screen.findByRole('alert')).toHaveTextContent('importe ton CV')
})

test('recharge les offres quand on change la période', async () => {
  const faux = vi.fn<typeof fetch>(() => Promise.resolve(new Response('[]')))
  vi.stubGlobal('fetch', faux)

  render(<App />)
  fireEvent.change(screen.getByLabelText('Publiées depuis'), { target: { value: '3' } })

  await waitFor(() => expect(faux).toHaveBeenLastCalledWith('/api/offres?jours=3'))
  expect(faux).toHaveBeenCalledWith('/api/offres?jours=14')
})
