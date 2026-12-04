import { render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App'

afterEach(() => {
  vi.unstubAllGlobals()
})

test("affiche que l'API répond", async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{"statut":"ok"}')))
  render(<App />)
  expect(await screen.findByText('API : ok')).toBeInTheDocument()
})

test('signale une API injoignable', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
  render(<App />)
  expect(await screen.findByText('API : injoignable')).toBeInTheDocument()
})
