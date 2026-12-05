import { render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App'

afterEach(() => {
  vi.unstubAllGlobals()
})

test("affiche les offres renvoyées par l'API", async () => {
  const offres = [
    { id: 'a', titre: 'Développeur React', entreprise: 'ika', score: 75 },
    { id: 'b', titre: 'Développeur web', entreprise: '', score: null },
  ]
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(offres))))

  render(<App />)

  const lignes = await screen.findAllByRole('listitem')
  expect(lignes).toHaveLength(2)
  expect(lignes[0]).toHaveTextContent('75 : Développeur React')
  expect(lignes[1]).toHaveTextContent('? : Développeur web')
  expect(lignes[1]).toHaveTextContent('Entreprise non communiquée')
})
