import { joursCivilsEntre, localDateKey } from './civilDate';

/** L'heure aujourd'hui, « Hier » la veille, puis le jour. En jours civils : compté
 *  par tranches de 24 heures, un mail d'avant-hier soir s'affichait « Hier » le
 *  surlendemain matin, et celui d'hier soir passait pour un mail du jour. */
export function dateDeCourrier(valeur: string, maintenant: Date = new Date()): string {
  const date = new Date(valeur);
  if (Number.isNaN(date.getTime())) return '';
  const jours = joursCivilsEntre(localDateKey(date), localDateKey(maintenant)) ?? 0;
  if (jours <= 0) return date.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
  if (jours === 1) return 'Hier';
  if (jours < 7) return date.toLocaleDateString('fr-FR', { weekday: 'short' });
  return date.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
}
