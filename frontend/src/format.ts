// Mises en forme partagées par plusieurs pages

// « 50-99 » → « 50 à 99 salariés »
export function effectif(taille: string | null) {
  return taille ? `${taille.replace('-', ' à ')} salariés` : 'effectif inconnu'
}
