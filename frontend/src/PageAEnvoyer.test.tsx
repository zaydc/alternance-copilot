import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import PageAEnvoyer from './PageAEnvoyer'

import type { components } from './schema-api'

type Dossier = components['schemas']['Dossier']
type Preparation = components['schemas']['EtatPreparation']
type Reponse = { status?: number; corps?: unknown }

const REPOS: Preparation = { en_cours: null, en_attente: 0, raison_attente: null, terminees: 0 }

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
    texte: 'Madame, Monsieur,',
    liens_linkedin: [],
    cv: 'profil',
    lettre: false,
    ...champs,
  }
}

// Une fausse API : pour chaque route (« méthode url »), ses réponses dans l'ordre, la dernière se répète.
// Une Response neuve à chaque appel : son corps ne se lit qu'une fois
function simulerApi(routes: Record<string, Reponse[]>) {
  const faux = vi.fn<typeof fetch>(async (url, init) => {
    const route = `${init?.method ?? 'GET'} ${String(url)}`
    const reponses = routes[route]
    if (!reponses) {
      throw new Error(`Route non simulée : ${route}`)
    }
    const reponse: Reponse = (reponses.length > 1 ? reponses.shift() : reponses[0]) ?? {}
    const { status = 200, corps } = reponse
    return new Response(corps === undefined ? null : JSON.stringify(corps), { status })
  })
  vi.stubGlobal('fetch', faux)
  return faux
}

// La file donnée, Claude au repos, et les autres routes utiles au test
function simulerFile(dossiers: Dossier[], autres: Record<string, Reponse[]> = {}) {
  return simulerApi({
    'GET /api/a-envoyer': [{ corps: dossiers }],
    'GET /api/preparation': [{ corps: REPOS }],
    ...autres,
  })
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

test('affiche la file et la candidature choisie', async () => {
  const dossiers = [
    dossier({ entreprise_id: 'a', nom: 'QANTEV', ce_que_fait: 'Logiciel pour les assureurs.' }),
    dossier({ entreprise_id: 'b', nom: 'WYLR', canal: 'contact', corps: 'Bonjour WYLR,' }),
  ]
  simulerFile(dossiers)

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

  // Autre candidature : React recrée le détail (key), on le relit
  expect(screen.getByRole('region', { name: 'Candidature choisie' })).toHaveTextContent(
    'Bonjour WYLR,',
  )
})

test('signale une file vide une fois chargée', async () => {
  simulerFile([])

  render(<PageAEnvoyer />)

  expect(await screen.findByText(/Rien à envoyer pour l'instant/)).toBeInTheDocument()
})

test("« J'ai postulé sur leur site » enregistre la candidature et passe à la suivante", async () => {
  const faux = simulerFile(
    [
      dossier({ entreprise_id: 'a', nom: 'QANTEV', page_carrieres: 'https://qantev.fr/jobs' }),
      dossier({ entreprise_id: 'b', nom: 'WYLR', corps: 'Bonjour WYLR,' }),
    ],
    {
      'POST /api/entreprises/a/candidature': [
        { status: 201, corps: { id: 1, statut: 'envoyée', date_envoi: '2026-12-06' } },
      ],
    },
  )

  render(<PageAEnvoyer />)
  expect(await screen.findByRole('link', { name: 'Page carrières' })).toHaveAttribute(
    'href',
    'https://qantev.fr/jobs',
  )
  fireEvent.click(screen.getByRole('button', { name: "J'ai postulé sur leur site" }))

  expect(await screen.findByText(/QANTEV : candidature enregistrée/)).toBeInTheDocument()
  expect(screen.getAllByRole('article')).toHaveLength(1)
  expect(screen.getByRole('region', { name: 'Candidature choisie' })).toHaveTextContent(
    'Bonjour WYLR,',
  )
  expect(faux).toHaveBeenLastCalledWith('/api/entreprises/a/candidature', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ canal: 'formulaire', destinataire: 'formulaire du site' }),
  })
})

test('« Passer » remet la candidature en fin de file', async () => {
  const dossiers = [
    dossier({ entreprise_id: 'a', nom: 'QANTEV' }),
    dossier({ entreprise_id: 'b', nom: 'WYLR' }),
    dossier({ entreprise_id: 'c', nom: 'BLUEWAY' }),
  ]
  simulerFile(dossiers)

  render(<PageAEnvoyer />)
  await screen.findAllByRole('article')
  fireEvent.click(screen.getByRole('button', { name: 'Passer' }))

  const noms = screen.getAllByRole('article').map((carte) => carte.querySelector('h2')?.textContent)
  expect(noms).toEqual(['WYLR', 'BLUEWAY', 'QANTEV'])
  expect(screen.getByRole('button', { name: 'WYLR' })).toHaveAttribute('aria-current', 'true')
})

test('« Pas pour moi » écarte l’entreprise', async () => {
  const faux = simulerFile([dossier({ entreprise_id: 'a' })], {
    'POST /api/entreprises/ecartees': [{ status: 204 }],
  })

  render(<PageAEnvoyer />)
  fireEvent.click(await screen.findByRole('button', { name: 'Pas pour moi' }))

  expect(await screen.findByText(/QANTEV : écartée/)).toBeInTheDocument()
  expect(screen.queryAllByRole('article')).toHaveLength(0)
  expect(faux).toHaveBeenLastCalledWith('/api/entreprises/ecartees', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ entreprise_ids: ['a'] }),
  })
})

test("par email : le message suit le destinataire, « Je l'ai envoyée » l'enregistre", async () => {
  const jeanne = {
    adresse: 'jeanne.martin@qantev.fr',
    sure: true,
    annuaire: true,
    detail: 'CTO, trouvée par annuaire',
    source: null,
    texte: 'Bonjour Jeanne Martin,',
  }
  const faux = simulerFile(
    [dossier({ canal: 'email', adresses: [jeanne], texte: 'Madame, Monsieur,' })],
    { 'POST /api/entreprises/a/candidature': [{ status: 201, corps: {} }] },
  )

  render(<PageAEnvoyer />)

  // L'adresse sûre est choisie d'office, avec le message qui lui est adressé
  const champ = await screen.findByLabelText('Destinataire')
  expect(champ).toHaveValue('jeanne.martin@qantev.fr')
  const detail = screen.getByRole('region', { name: 'Candidature choisie' })
  expect(detail).toHaveTextContent('Bonjour Jeanne Martin,')

  // Une autre adresse, saisie à la main : le message générique
  fireEvent.change(champ, { target: { value: 'rh@qantev.fr' } })
  expect(detail).toHaveTextContent('Adresse saisie à la main')
  expect(detail).toHaveTextContent('Madame, Monsieur,')

  fireEvent.click(screen.getByRole('button', { name: "Je l'ai envoyée" }))

  expect(await screen.findByText(/QANTEV : candidature enregistrée/)).toBeInTheDocument()
  expect(faux).toHaveBeenLastCalledWith('/api/entreprises/a/candidature', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ canal: 'email', destinataire: 'rh@qantev.fr' }),
  })
})

test('par LinkedIn : « Invitation envoyée » demande la personne contactée', async () => {
  const faux = simulerFile(
    [
      dossier({
        canal: 'contact',
        note_linkedin: 'Bonjour, votre produit m’intéresse.',
        liens_linkedin: [
          {
            libelle: 'Recrutement / RH',
            url: 'https://www.linkedin.com/search/results/people/',
          },
        ],
      }),
    ],
    { 'POST /api/entreprises/a/candidature': [{ status: 201, corps: {} }] },
  )

  render(<PageAEnvoyer />)

  expect(await screen.findByRole('link', { name: 'Recrutement / RH' })).toBeInTheDocument()
  expect(screen.getByText('Bonjour, votre produit m’intéresse.')).toBeInTheDocument()
  const bouton = screen.getByRole('button', { name: 'Invitation envoyée' })
  expect(bouton).toBeDisabled()

  fireEvent.change(screen.getByLabelText('Personne contactée sur LinkedIn'), {
    target: { value: 'Jeanne Martin' },
  })
  fireEvent.click(bouton)

  expect(await screen.findByText(/QANTEV : candidature enregistrée/)).toBeInTheDocument()
  expect(faux).toHaveBeenLastCalledWith('/api/entreprises/a/candidature', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ canal: 'linkedin', destinataire: 'Jeanne Martin' }),
  })
})

test("pièces à joindre : le CV et la lettre se téléchargent depuis l'API", async () => {
  const dossiers = [dossier({ entreprise_id: 'qantev', cv: 'adapte', lettre: true })]
  simulerFile(dossiers)

  render(<PageAEnvoyer />)

  const cv = await screen.findByRole('link', { name: 'CV adapté' })
  expect(cv).toHaveAttribute('href', '/api/entreprises/qantev/cv')
  expect(cv).toHaveAttribute('download')
  expect(screen.getByRole('link', { name: 'Lettre de motivation' })).toHaveAttribute(
    'href',
    '/api/entreprises/qantev/lettre',
  )
})

test('pièces à joindre : le CV du profil à défaut, rien sans CV ni sur LinkedIn', async () => {
  const dossiers = [
    dossier({ entreprise_id: 'a', nom: 'QANTEV', canal: 'email', cv: 'profil' }),
    dossier({ entreprise_id: 'b', nom: 'HIBOO', cv: null }),
    dossier({ entreprise_id: 'c', nom: 'WYLR', canal: 'contact' }),
  ]
  simulerFile(dossiers)

  render(<PageAEnvoyer />)

  // Par email aussi : le CV se joint à l'email
  expect(await screen.findByRole('link', { name: 'Mon CV (pas de CV adapté)' })).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Lettre de motivation' })).not.toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'HIBOO' }))

  expect(screen.getByRole('region', { name: 'Candidature choisie' })).toHaveTextContent(
    'Aucun CV à joindre : importe ton CV dans Profil.',
  )
  expect(screen.queryByRole('link', { name: /CV/ })).not.toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'WYLR' }))

  // Une invitation LinkedIn n'a pas de pièce jointe
  expect(screen.getByRole('region', { name: 'Candidature choisie' })).not.toHaveTextContent(
    'Pièces à joindre',
  )
})

test('« Préparer 5 de plus » met Claude au travail', async () => {
  const faux = simulerFile([], {
    'POST /api/preparation': [{ status: 202, corps: { ...REPOS, en_attente: 5 } }],
  })

  render(<PageAEnvoyer />)
  await screen.findByText(/Rien à envoyer pour l'instant/)
  fireEvent.click(screen.getByRole('button', { name: 'Préparer 5 de plus' }))

  expect(await screen.findByText('5 en attente de préparation')).toBeInTheDocument()
  expect(screen.getByText(/Claude prépare les prochaines candidatures/)).toBeInTheDocument()
  expect(faux).toHaveBeenLastCalledWith('/api/preparation', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ nombre: 5 }),
  })
})

test("« Préparer 5 de plus » affiche le refus de l'API", async () => {
  simulerFile([], {
    'POST /api/preparation': [{ status: 409, corps: { detail: 'Importe ton CV dans Profil.' } }],
  })

  render(<PageAEnvoyer />)
  await screen.findByText(/Rien à envoyer pour l'instant/)
  fireEvent.click(screen.getByRole('button', { name: 'Préparer 5 de plus' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Importe ton CV dans Profil.')
})

test("l'avancement se relit tout seul et la candidature préparée apparaît", async () => {
  // Faux minuteurs : le test avance l'horloge de 10 s sans les attendre
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const faux = simulerApi({
    'GET /api/a-envoyer': [{ corps: [] }, { corps: [dossier({ nom: 'QANTEV' })] }],
    'GET /api/preparation': [
      { corps: { ...REPOS, en_cours: 'QANTEV' } },
      { corps: { ...REPOS, terminees: 1 } },
    ],
  })

  render(<PageAEnvoyer />)
  expect(await screen.findByText(/Claude prépare QANTEV/)).toBeInTheDocument()

  // 10 s plus tard : la préparation est finie, la file est relue
  await act(() => vi.advanceTimersByTimeAsync(10_000))

  expect(await screen.findByRole('article')).toHaveTextContent('QANTEV')
  expect(screen.queryByText(/Claude prépare/)).not.toBeInTheDocument()

  // Claude au repos : plus rien n'est relu
  await act(() => vi.advanceTimersByTimeAsync(30_000))
  expect(faux.mock.calls.filter(([url]) => url === '/api/preparation')).toHaveLength(2)
})

test('limite Claude atteinte : « Relancer » reprend la préparation', async () => {
  const faux = simulerApi({
    'GET /api/a-envoyer': [{ corps: [] }],
    'GET /api/preparation': [
      { corps: { ...REPOS, en_attente: 3, raison_attente: 'Reportée : limite atteinte' } },
    ],
    'POST /api/preparation/reprise': [
      { status: 202, corps: { ...REPOS, en_cours: 'QANTEV', en_attente: 2 } },
    ],
  })

  render(<PageAEnvoyer />)
  expect(
    await screen.findByText(
      '3 en attente de préparation : limite Claude atteinte, reprise plus tard',
    ),
  ).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Relancer' }))

  expect(await screen.findByText(/Claude prépare QANTEV/)).toHaveTextContent('2 en attente')
  expect(faux).toHaveBeenLastCalledWith(
    '/api/preparation/reprise',
    expect.objectContaining({ method: 'POST' }),
  )
})
