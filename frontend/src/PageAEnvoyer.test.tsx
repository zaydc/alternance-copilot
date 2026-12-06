import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import PageAEnvoyer from './PageAEnvoyer'

import type { components } from './schema-api'

type Dossier = components['schemas']['Dossier']

function dossier(champs: Partial<Dossier>): Dossier {
  return {
    entreprise_id: 'a',
    nom: 'QANTEV',
    ville: 'Saint-Mande',
    distance_km: 15.9,
    taille: '50-99',
    secteur: 'Édition de logiciels',
    categorie: 'PME',
    canal: 'site',
    objet: 'Candidature spontanée',
    corps: 'Madame, Monsieur,',
    ce_que_fait: null,
    personnalise: true,
    note_linkedin: null,
    site_web: null,
    page_carrieres: null,
    offres_alternance: [],
    sources: [],
    adresses: [],
    ...champs,
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('affiche la file et la candidature choisie', async () => {
  const dossiers = [
    dossier({ entreprise_id: 'a', nom: 'QANTEV', ce_que_fait: 'Logiciel pour les assureurs.' }),
    dossier({ entreprise_id: 'b', nom: 'WYLR', canal: 'contact', corps: 'Bonjour WYLR,' }),
  ]
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(dossiers))))

  render(<PageAEnvoyer />)

  const cartes = await screen.findAllByRole('article')
  expect(cartes).toHaveLength(2)
  expect(cartes[0]).toHaveTextContent('Sur leur site')
  expect(cartes[1]).toHaveTextContent('Contact à trouver')
  expect(cartes[0]).toHaveTextContent('50 à 99 salariés')
  // La première candidature de la file est affichée d'office
  const detail = screen.getByRole('region', { name: 'Candidature choisie' })
  expect(detail).toHaveTextContent('Logiciel pour les assureurs.')
  expect(detail).toHaveTextContent('Madame, Monsieur,')

  fireEvent.click(screen.getByRole('button', { name: 'WYLR' }))

  expect(detail).toHaveTextContent('Bonjour WYLR,')
})

test('signale une file vide une fois chargée', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('[]')))

  render(<PageAEnvoyer />)

  expect(await screen.findByText(/Rien à envoyer pour l'instant/)).toBeInTheDocument()
})
