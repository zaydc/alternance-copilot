// Pour les tests : des données complètes, dont chaque test ne change que ce qui l'intéresse
import type { components } from './schema-api'

type Dossier = components['schemas']['Dossier']

export function dossier(champs: Partial<Dossier>): Dossier {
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
