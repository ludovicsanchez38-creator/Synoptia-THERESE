import type { Contact } from '../services/api/memory';

/** Une page du GET /contacts : le moteur n'en rend pas plus à la fois. */
const PAGE = 200;
/** Cinq mille fiches. Au-delà, la liste se dit incomplète au lieu de figer l'écran. */
const PAGES_AU_PLUS = 25;

export interface Carnet {
  contacts: Contact[];
  /** Vrai s'il reste des fiches que l'écran n'a pas lues : à dire, jamais à taire. */
  incomplet: boolean;
}

/**
 * 0.94 : le carnet entier, page après page.
 *
 * Chaque écran lisait la première page, cinquante fiches ou deux cents, les plus récentes. Chez un artisan qui a trois cents clients,
 * la relance posée sur une fiche ancienne n'apparaissait pas, son projet s'ouvrait sur « Aucun contact », et Rechercher disait
 * qu'elle n'existe pas. La fonction de lecture est donnée par l'appelant.
 */
export async function toutLeCarnet(lire: (debut: number, nombre: number) => Promise<Contact[]>): Promise<Carnet> {
  const fiches = new Map<string, Contact>();
  const carnet = (incomplet: boolean): Carnet => ({ contacts: [...fiches.values()], incomplet });
  for (let page = 0; page < PAGES_AU_PLUS; page += 1) {
    let lues: Contact[];
    try {
      lues = await lire(page * PAGE, PAGE);
      if (!Array.isArray(lues)) throw new Error('Page du carnet illisible.');
    } catch (erreur) {
      // Sans la première page, rien à montrer. Après elle, ce qui est lu reste, et la liste se dit incomplète.
      if (page === 0) throw erreur;
      return carnet(true);
    }
    const avant = fiches.size;
    for (const fiche of lues) if (!fiches.has(fiche.id)) fiches.set(fiche.id, fiche);
    if (lues.length < PAGE) return carnet(false);
    if (fiches.size === avant) break;
  }
  return carnet(true);
}

const ORDRE = new Intl.Collator('fr', { sensitivity: 'base', numeric: true });
const nom = (fiche: Contact) => [fiche.first_name, fiche.last_name].filter(Boolean).join(' ') || fiche.company || fiche.email || '';

/** Dans une liste à dérouler, trois cents noms se cherchent par l'alphabet, pas par la date de leur fiche. */
export const rangerParNom = (contacts: readonly Contact[]): Contact[] => [...contacts].sort((a, b) => ORDRE.compare(nom(a), nom(b)));
