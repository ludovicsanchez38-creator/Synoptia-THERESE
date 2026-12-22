/**
 * Clé de date CIVILE locale (YYYY-MM-DD).
 *
 * Harmonisation 17/07 : ne JAMAIS dériver une clé de jour via
 * `toISOString().split('T')[0]` - c'est la date UTC. En France (UTC+1/+2),
 * minuit local appartient encore à la veille UTC : toutes les cellules du
 * calendrier étaient décalées d'un jour (anneau « aujourd'hui » sur demain,
 * événements du vendredi rangés dans la case du samedi).
 */
export function localDateKey(d: Date): string {
  const month = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${d.getFullYear()}-${month}-${day}`;
}

const parisFormatter = new Intl.DateTimeFormat('fr-FR', {
  timeZone: 'Europe/Paris',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
});

/** Jour civil de Paris porté par une valeur ISO éventuellement zonée. */
export function parisDateKey(value: string): string {
  const literal = value.slice(0, 10);
  const hasExplicitTimezone = /(?:Z|[+-]\d{2}:\d{2})$/i.test(value);
  if (!hasExplicitTimezone) return literal;

  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return literal;
  const parts = Object.fromEntries(
    parisFormatter.formatToParts(parsed).map((part) => [part.type, part.value]),
  );
  return `${parts.year}-${parts.month}-${parts.day}`;
}

/** Une échéance est dépassée seulement si son JOUR civil est antérieur. */
export function isPastParisCivilDate(value: string, now: Date = new Date()): boolean {
  return parisDateKey(value) < parisDateKey(now.toISOString());
}


/** B-369 : une clé civile « YYYY-MM-DD » se lit en composants LOCAUX. `new
 * Date('YYYY-MM-DD')` construit minuit UTC : à l'ouest de Greenwich, c'est la
 * veille. */
export function parseLocalDateKey(key: string): Date {
  const [y, m, d] = key.slice(0, 10).split('-').map(Number);
  return new Date(y, (m || 1) - 1, d || 1);
}

/** Calcule sur les clés civiles, indépendamment des changements d’heure. */
export function ajouterJoursCivils(cle: string, jours: number): string {
  const date = new Date(`${cle}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + jours);
  return Number.isNaN(date.getTime()) ? '' : date.toISOString().split('T')[0];
}

export function joursCivilsEntre(debut: string, fin: string): number | null {
  const jours = (Date.parse(`${fin}T00:00:00Z`) - Date.parse(`${debut}T00:00:00Z`)) / 86_400_000;
  return Number.isFinite(jours) ? jours : null;
}

/** B-1487 : le jour d'un rendez-vous daté est celui du poste. Couper la
 * chaîne rendait le jour du décalage écrit (Paris pour l'agenda local, UTC
 * pour certains CalDAV) : 2 h à Paris tombait le lendemain en Martinique.
 * Une heure sans fuseau se lit déjà comme heure locale. */
function jourDuPoste(instant: string | null | undefined): string {
  if (!instant) return '';
  const date = new Date(instant);
  return Number.isNaN(date.getTime()) ? instant.slice(0, 10) : localDateKey(date);
}

interface EvenementCivil {
  all_day?: boolean | null;
  start_date?: string | null;
  end_date?: string | null;
  start_datetime?: string | null;
  end_datetime?: string | null;
}

/** Un rendez-vous sur toute la journée reste en cours jusqu'à la fin de son dernier jour civil. */
export function isPastCalendarEvent(evenement: EvenementCivil, now: Date = new Date()): boolean {
  if (evenement.end_date && (evenement.all_day || !evenement.end_datetime)) {
    return evenement.end_date < localDateKey(now);
  }
  return Boolean(evenement.end_datetime && new Date(evenement.end_datetime).getTime() < now.getTime());
}

/** 0.93 : un salon du 12 à 9 h au 14 à 18 h, un déplacement de trois jours : à partir de
 * vingt-quatre heures, un rendez-vous horodaté occupe ses jours comme une journée entière.
 * Il n'apparaissait que le premier, et les suivants passaient pour libres. */
export function dureDesJours(evenement: EvenementCivil): boolean {
  if (evenement.all_day || !evenement.start_datetime || !evenement.end_datetime) return false;
  return new Date(evenement.end_datetime).getTime() - new Date(evenement.start_datetime).getTime() >= 24 * 3600 * 1000;
}

/** B-379 : toutes les clés de jour qu'un événement occupe. Une journée entière
 * couvre [start_date, end_date] (fin INCLUSIVE dans l'application, cf.
 * BUG-144) ; un rendez-vous horodaté garde sa clé de début (la grille le
 * positionne par sa durée, cf. B-058), sauf s'il dure des jours. */
export function clesDeJoursCouverts(evenement: EvenementCivil): string[] {
  const debut = evenement.start_date || jourDuPoste(evenement.start_datetime);
  if (!debut) return [];
  // Une fin à minuit n'occupe pas le jour qui commence : une milliseconde avant.
  const dernier = dureDesJours(evenement)
    ? localDateKey(new Date(new Date(evenement.end_datetime!).getTime() - 1))
    : evenement.all_day ? evenement.end_date : null;
  if (!dernier || dernier <= debut) return [debut];
  const cles: string[] = [];
  const fin = parseLocalDateKey(dernier);
  for (let jour = parseLocalDateKey(debut); jour <= fin && cles.length < 366; jour.setDate(jour.getDate() + 1)) {
    cles.push(localDateKey(jour));
  }
  return cles;
}
