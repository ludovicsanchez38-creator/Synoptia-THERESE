const NOMS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'];

/** « 12345 » se lit « du lundi au vendredi » ; jumeau de `jours_en_clair` (services/programmations.py). */
export function joursEnClair(jours: string): string {
  if (jours === '1234567') return 'tous les jours';
  if (jours === '12345') return 'du lundi au vendredi';
  if (jours.length === 6) return `tous les jours sauf le ${NOMS.find((_, i) => !jours.includes(String(i + 1)))}`;
  const noms = [...jours].map((jour) => NOMS[Number(jour) - 1]);
  return `le ${noms.length > 1 ? `${noms.slice(0, -1).join(', ')} et ${noms.at(-1)}` : noms[0]}`;
}

/** « 2027-01-14 » et « 09:00 » se lisent « jeudi 14 janvier 2027, 9 h ». */
export function momentEnClair(jour: string, heure: string | null): string {
  const date = new Date(`${jour}T00:00:00`);
  if (!jour || Number.isNaN(date.getTime())) return [jour, heure].filter(Boolean).join(' ');
  const enClair = date.toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  const [h, m] = (heure ?? '').split(':');
  return heure ? `${enClair}, ${Number(h)} h${m && m !== '00' ? ` ${m}` : ''}` : enClair;
}
