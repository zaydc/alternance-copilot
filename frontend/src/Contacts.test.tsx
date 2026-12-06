import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import Contacts from './Contacts'
import { simulerApi } from './simulerApi'

import type { components } from './schema-api'

type DonneesContacts = components['schemas']['Contacts']
type Trouvee = components['schemas']['AdresseTrouvee']

const URL = '/api/entreprises/a/contacts'

function contacts(champs: Partial<DonneesContacts> = {}): DonneesContacts {
  return {
    dirigeants: [{ prenom: 'Jeanne', nom: 'Martin', qualite: 'Présidente' }],
    registre_injoignable: false,
    publiees: [
      {
        adresse: 'contact@qantev.fr',
        usage: 'contact',
        verifiee: true,
        source: 'https://qantev.fr',
      },
      { adresse: 'rh@qantev.fr', usage: 'recrutement', verifiee: false, source: null },
    ],
    trouvees: [],
    recommandation: null,
    domaine: 'qantev.fr',
    format: null,
    annuaire: null,
    telephone: null,
    liens_linkedin: [{ libelle: 'Recrutement / RH', url: 'https://www.linkedin.com/search/rh' }],
    ...champs,
  }
}

function trouvee(email: string, poste: string): Trouvee {
  return { email, poste, score: 90, statut: 'valid' }
}

const QUOTAS = { hunter: { recherches: 12, verifications: 40 }, prospeo: { credits: 80 } }

function afficher() {
  const onChange = vi.fn<() => Promise<void>>(async () => {})
  render(<Contacts entrepriseId="a" onChange={onChange} />)
  return onChange
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('dirigeants, adresses publiées, LinkedIn et crédits restants', async () => {
  simulerApi({ [`GET ${URL}`]: [{ corps: contacts() }], 'GET /api/quotas': [{ corps: QUOTAS }] })

  afficher()

  expect(await screen.findByText('Jeanne Martin, Présidente')).toBeInTheDocument()
  expect(screen.getByText(/contact@qantev\.fr/).closest('li')).toHaveTextContent('vérifiée')
  expect(screen.getByText(/rh@qantev\.fr/).closest('li')).toHaveTextContent(
    'absente de la page : ne pas utiliser',
  )
  expect(screen.getByRole('link', { name: 'Recrutement / RH' })).toBeInTheDocument()
  // Le domaine proposé par l'API est prérempli
  expect(screen.getByLabelText('Domaine')).toHaveValue('qantev.fr')
  expect(await screen.findByText('Hunter : 12 recherches, 40 vérifications')).toBeInTheDocument()
  expect(screen.getByText('Prospeo : 80 crédits')).toBeInTheDocument()
})

test('« Cette personne » : la recherche, puis l’adresse trouvée dans le tableau', async () => {
  const faux = simulerApi({
    [`GET ${URL}`]: [
      { corps: contacts() },
      {
        corps: contacts({ trouvees: [trouvee('jeanne.martin@qantev.fr', 'Jeanne Martin · CTO')] }),
      },
    ],
    'GET /api/quotas': [{ corps: QUOTAS }],
    [`POST ${URL}/personne`]: [
      { corps: { adresse: 'jeanne.martin@qantev.fr', fournisseur: 'Hunter', statut: null } },
    ],
  })

  const onChange = afficher()
  const cettePersonne = await screen.findByRole('button', { name: 'Cette personne' })
  // Personne choisie : rien à chercher
  expect(cettePersonne).toBeDisabled()
  fireEvent.change(screen.getByLabelText("Chercher l'adresse de"), {
    target: { value: 'Jeanne Martin' },
  })
  fireEvent.click(cettePersonne)

  expect(await screen.findByText('Hunter a trouvé jeanne.martin@qantev.fr.')).toBeInTheDocument()
  expect(faux).toHaveBeenCalledWith(
    `${URL}/personne`,
    expect.objectContaining({
      body: JSON.stringify({ domaine: 'qantev.fr', prenom: 'Jeanne', nom: 'Martin' }),
    }),
  )
  const ligne = screen.getByRole('row', { name: /jeanne\.martin@qantev\.fr/ })
  expect(within(ligne).getByText('valide')).toBeInTheDocument()
  // La fiche est relue : l'adresse devient un destinataire proposé pour l'email
  expect(onChange).toHaveBeenCalled()
})

test('un domaine mal formé n’est pas envoyé', async () => {
  simulerApi({ [`GET ${URL}`]: [{ corps: contacts() }], 'GET /api/quotas': [{ corps: QUOTAS }] })

  afficher()
  fireEvent.change(await screen.findByLabelText("Chercher l'adresse de"), {
    target: { value: 'Jeanne Martin' },
  })
  expect(screen.getByRole('button', { name: 'Cette personne' })).toBeEnabled()
  fireEvent.change(screen.getByLabelText('Domaine'), { target: { value: 'pas un domaine' } })

  expect(screen.getByRole('button', { name: 'Cette personne' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Tout le domaine' })).toBeDisabled()
})

test('ni Hunter ni Prospeo : la clé à ajouter, aucun bouton payant, les adresses déjà trouvées', async () => {
  simulerApi({
    [`GET ${URL}`]: [{ corps: contacts({ trouvees: [trouvee('cto@qantev.fr', 'CTO')] }) }],
    'GET /api/quotas': [{ corps: { hunter: null, prospeo: null } }],
  })

  afficher()

  expect(await screen.findByText(/Ajoute HUNTER_API_KEY ou PROSPEO_API_KEY/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Cette personne' })).not.toBeInTheDocument()
  // Déjà en base : relire ces adresses ne demande aucune clé
  expect(screen.getByRole('row', { name: /cto@qantev\.fr/ })).toBeInTheDocument()
})

test('« Tout le domaine » puis « Déduire » : une adresse invalide est signalée', async () => {
  simulerApi({
    [`GET ${URL}`]: [{ corps: contacts() }, { corps: contacts({ format: 'prenom.nom' }) }],
    'GET /api/quotas': [{ corps: QUOTAS }],
    [`POST ${URL}/domaine`]: [{ corps: { format: 'prenom.nom', adresses: 3 } }],
    [`POST ${URL}/deduction`]: [
      { corps: { adresse: 'jeanne.martin@qantev.fr', fournisseur: 'Hunter', statut: 'invalid' } },
    ],
  })

  afficher()
  // Sans format connu, rien à déduire
  await screen.findByRole('button', { name: 'Tout le domaine' })
  expect(screen.queryByRole('button', { name: 'Déduire' })).not.toBeInTheDocument()
  fireEvent.click(await screen.findByRole('button', { name: 'Tout le domaine' }))

  expect(
    await screen.findByText('3 adresses sur qantev.fr, format : prenom.nom@qantev.fr.'),
  ).toBeInTheDocument()
  fireEvent.change(screen.getByLabelText("Chercher l'adresse de"), {
    target: { value: 'Jeanne Martin' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Déduire' }))

  expect(await screen.findByRole('alert')).toHaveTextContent(
    "jeanne.martin@qantev.fr : adresse invalide, ne l'utilise pas.",
  )
})

test('« Qui contacter en priorité ? » : la recommandation de Claude', async () => {
  const deux = [trouvee('rh@qantev.fr', 'RH'), trouvee('cto@qantev.fr', 'CTO')]
  const raison = { email: 'cto@qantev.fr', raison: "Il dirige l'équipe technique." }
  simulerApi({
    [`GET ${URL}`]: [
      { corps: contacts({ trouvees: deux }) },
      { corps: contacts({ trouvees: deux, recommandation: raison }) },
    ],
    'GET /api/quotas': [{ corps: QUOTAS }],
    [`POST ${URL}/recommandation`]: [{ corps: raison }],
  })

  afficher()
  fireEvent.click(await screen.findByRole('button', { name: 'Qui contacter en priorité ?' }))

  expect(
    await screen.findByText("Recommandé : cto@qantev.fr. Il dirige l'équipe technique."),
  ).toBeInTheDocument()
  expect(
    screen.queryByRole('button', { name: 'Qui contacter en priorité ?' }),
  ).not.toBeInTheDocument()
})

test('une erreur de l’API est affichée, une 422 aussi', async () => {
  simulerApi({
    [`GET ${URL}`]: [{ corps: contacts({ format: 'prenom.nom' }) }],
    'GET /api/quotas': [{ corps: QUOTAS }],
    [`POST ${URL}/domaine`]: [
      { status: 409, corps: { detail: 'Plus de recherches Hunter ce mois-ci.' } },
    ],
    [`POST ${URL}/personne`]: [{ status: 422, corps: { detail: [{ msg: 'invalide' }] } }],
  })

  afficher()
  fireEvent.click(await screen.findByRole('button', { name: 'Tout le domaine' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Plus de recherches Hunter ce mois-ci.',
  )

  fireEvent.change(screen.getByLabelText("Chercher l'adresse de"), {
    target: { value: 'Jeanne Martin' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Cette personne' }))
  expect(await screen.findByText("Requête refusée par l'API.")).toBeInTheDocument()
})
