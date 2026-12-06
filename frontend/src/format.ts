// Mises en forme partagées par plusieurs pages
import type { components } from './schema-api'

// Le canal conseillé par l'API, tel qu'il s'affiche
export const CANAUX: Record<components['schemas']['Dossier']['canal'], string> = {
  email: 'Par email',
  site: 'Sur leur site',
  contact: 'Contact à trouver',
}

// « 50-99 » → « 50 à 99 salariés »
export function effectif(taille: string | null) {
  return taille ? `${taille.replace('-', ' à ')} salariés` : 'effectif inconnu'
}
