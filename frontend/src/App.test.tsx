import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App'

afterEach(() => {
  vi.unstubAllGlobals()
})

test('la barre de navigation mène à chaque page', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>(() => Promise.resolve(new Response('[]'))),
  )

  render(
    <MemoryRouter initialEntries={['/suivi']}>
      <App />
    </MemoryRouter>,
  )
  expect(screen.getByRole('heading', { level: 1, name: 'Suivi' })).toBeInTheDocument()

  fireEvent.click(screen.getByRole('link', { name: 'Offres' }))
  expect(await screen.findByRole('heading', { level: 1, name: 'Offres' })).toBeInTheDocument()
})
