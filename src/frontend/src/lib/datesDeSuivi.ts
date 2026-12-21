import { ajouterJoursCivils, parisDateKey, parseLocalDateKey } from './civilDate';

export interface DateProposee {
  cle: string;
  libelle: string;
}

const JOUR_COMPLET = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' });

/** « vendredi 25 décembre » pour une clé civile AAAA-MM-JJ. */
export function jourEnClair(cle: string): string {
  return JOUR_COMPLET.format(parseLocalDateKey(cle));
}

function premierJourOuvre(cle: string): string {
  const jour = parseLocalDateKey(cle).getDay();
  return ajouterJoursCivils(cle, jour === 6 ? 2 : jour === 0 ? 1 : 0);
}

/**
 * Trois dates au plus pour attendre une réponse : le prochain vendredi (la
 * date que l'on dit le plus souvent), trois jours, une semaine. Jamais un
 * week-end, jamais demain : une réponse demande un peu de temps.
 */
export function propositionsDeSuivi(maintenant: Date = new Date()): DateProposee[] {
  const aujourdhui = parisDateKey(maintenant.toISOString());
  const jour = parseLocalDateKey(aujourdhui).getDay();
  const versVendredi = ((5 - jour + 7) % 7) || 7;
  const cles = [
    ajouterJoursCivils(aujourdhui, versVendredi >= 2 ? versVendredi : versVendredi + 7),
    premierJourOuvre(ajouterJoursCivils(aujourdhui, 3)),
    premierJourOuvre(ajouterJoursCivils(aujourdhui, 7)),
  ];
  return [...new Set(cles)].sort().map((cle) => ({ cle, libelle: jourEnClair(cle) }));
}

/** Première date qu'on peut choisir dans le calendrier. */
export function lendemain(maintenant: Date = new Date()): string {
  return ajouterJoursCivils(parisDateKey(maintenant.toISOString()), 1);
}
