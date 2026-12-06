// Pour les tests : une fausse API, à la place de fetch
import { vi } from 'vitest'

export type Reponse = { status?: number; corps?: unknown }

// Pour chaque route (« méthode url »), ses réponses dans l'ordre, la dernière se répète.
// Une Response neuve à chaque appel : son corps ne se lit qu'une fois
export function simulerApi(routes: Record<string, Reponse[]>) {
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
