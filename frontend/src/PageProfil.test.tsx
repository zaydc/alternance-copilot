import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import PageProfil from './PageProfil'
import { simulerApi } from './simulerApi'

import type { components } from './schema-api'

// Le bloc Automatisation a ses propres tests (Automatisation.test.tsx) : remplacé ici par un composant vide,
// pour que ces tests ne parlent que du profil
vi.mock('./Automatisation', () => ({ default: () => null }))

type EtatProfil = components['schemas']['EtatProfil']
type Profil = components['schemas']['Profil']

const PROFIL: Profil = {
  titre_recherche: 'Développeur full stack (alternance)',
  formation: 'BUT Informatique, 3e année',
  niveau_diplome: 6,
  rythme_alternance: '1 semaine / 1 semaine',
  competences: { Langages: ['Python', 'TypeScript'], Outils: ['Docker'] },
  experiences: [
    {
      poste: 'Développeur',
      entreprise: "Terres d'ailleurs",
      periode: '2025',
      realisations: ['Site vitrine en React'],
    },
  ],
  projets: [],
  langues: [],
  points_forts: ['Rigueur'],
}

function etat(champs: Partial<EtatProfil> = {}): EtatProfil {
  return {
    cv: true,
    profil: PROFIL,
    complements: '',
    signature: '',
    modele_cv: false,
    ...champs,
  }
}

// Choisir un fichier comme le ferait l'utilisateur dans la boîte de dialogue
async function choisir(libelle: string, fichier: File) {
  fireEvent.change(await screen.findByLabelText(libelle), { target: { files: [fichier] } })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('le profil extrait : seules les rubriques que le CV contient', async () => {
  simulerApi({ 'GET /api/profil': [{ corps: etat() }] })

  render(<PageProfil />)

  expect(
    await screen.findByRole('heading', { name: 'Développeur full stack (alternance)' }),
  ).toBeInTheDocument()
  expect(screen.getByText('Niveau visé : Bac+3')).toBeInTheDocument()
  expect(screen.getByText('Docker')).toBeInTheDocument()
  expect(screen.getByText('Site vitrine en React')).toBeInTheDocument()
  // Ni projet ni langue dans ce CV : pas de rubrique vide
  expect(screen.queryByRole('heading', { name: 'Projets' })).not.toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Langues' })).not.toBeInTheDocument()
})

test('importer un CV : le fichier part en multipart, puis le profil s’affiche', async () => {
  const faux = simulerApi({
    'GET /api/profil': [{ corps: etat({ cv: false, profil: null }) }],
    'PUT /api/profil/cv': [{ corps: etat() }],
  })

  render(<PageProfil />)
  expect(await screen.findByText('Aucun CV importé.')).toBeInTheDocument()
  const bouton = screen.getByRole('button', { name: 'Importer le CV' })
  // Aucun fichier choisi : rien à envoyer
  expect(bouton).toBeDisabled()
  const cv = new File(['%PDF-1.4'], 'cv.pdf', { type: 'application/pdf' })
  await choisir('CV en PDF', cv)
  fireEvent.click(bouton)

  expect(screen.getByText('Claude lit ton CV (environ 30 s).')).toBeInTheDocument()
  expect(await screen.findByText(/CV importé et lu/)).toBeInTheDocument()
  expect(
    screen.getByRole('heading', { name: 'Développeur full stack (alternance)' }),
  ).toBeInTheDocument()
  const [url, init = {}] = faux.mock.calls[1]
  expect([url, init.method]).toEqual(['/api/profil/cv', 'PUT'])
  // Un FormData, sans Content-Type écrit à la main : le navigateur ajoute la frontière (boundary)
  expect((init.body as FormData).get('fichier')).toBe(cv)
  expect(init.headers).toBeUndefined()
})

test('lecture échouée : le message de l’API, puis « Extraire le profil »', async () => {
  const lu = etat()
  const nonLu = etat({ profil: null })
  simulerApi({
    'GET /api/profil': [{ corps: etat({ cv: false, profil: null }) }, { corps: nonLu }],
    'PUT /api/profil/cv': [
      { status: 502, corps: { detail: 'CV importé, mais pas encore lu : Claude ne répond pas.' } },
    ],
    'POST /api/profil/extraction': [{ corps: lu }],
  })

  render(<PageProfil />)
  await choisir('CV en PDF', new File(['%PDF-1.4'], 'cv.pdf', { type: 'application/pdf' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Importer le CV' }))

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'CV importé, mais pas encore lu : Claude ne répond pas.',
  )
  // L'état est relu : le CV est là, il reste à le faire lire
  expect(await screen.findByText(/Le CV a changé depuis la dernière lecture/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Extraire le profil' }))

  expect(await screen.findByText('Profil extrait.')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Extraire le profil' })).not.toBeInTheDocument()
})

test('compléments : « Enregistrer » seulement s’il y a un changement', async () => {
  const faux = simulerApi({
    'GET /api/profil': [{ corps: etat({ complements: 'Disponible en septembre.' }) }],
    'PUT /api/profil/complements': [
      { corps: etat({ complements: 'Je reprends PathoCollab cette année.' }) },
    ],
  })

  render(<PageProfil />)
  const zone = await screen.findByRole('textbox', { name: 'Compléments' })
  expect(zone).toHaveValue('Disponible en septembre.')
  const section = zone.closest('section') as HTMLElement
  const enregistrer = section.querySelector('button') as HTMLButtonElement
  expect(enregistrer).toBeDisabled()

  fireEvent.change(zone, { target: { value: 'Je reprends PathoCollab cette année.' } })
  fireEvent.click(enregistrer)

  expect(await screen.findByText(/Compléments enregistrés/)).toBeInTheDocument()
  expect(faux).toHaveBeenCalledWith(
    '/api/profil/complements',
    expect.objectContaining({
      method: 'PUT',
      body: JSON.stringify({ texte: 'Je reprends PathoCollab cette année.' }),
    }),
  )
})

test('un modèle refusé : le message de l’API', async () => {
  simulerApi({
    'GET /api/profil': [{ corps: etat() }],
    'PUT /api/profil/modele': [
      {
        status: 422,
        corps: { detail: "Ce fichier n'est pas un export Claude Design lisible." },
      },
    ],
  })

  render(<PageProfil />)
  await choisir('Export HTML du CV', new File(['<html></html>'], 'cv.html', { type: 'text/html' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Importer le modèle' }))

  expect(await screen.findByRole('alert')).toHaveTextContent(
    "Ce fichier n'est pas un export Claude Design lisible.",
  )
})

test('sans profil : ce qu’il faut faire', async () => {
  simulerApi({ 'GET /api/profil': [{ corps: etat({ cv: false, profil: null }) }] })

  render(<PageProfil />)

  expect(await screen.findByRole('heading', { name: 'Pas encore de profil' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Extraire le profil' })).not.toBeInTheDocument()
})
