const NOMS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'];

/** « 12345 » se lit « du lundi au vendredi » ; jumeau de `jours_en_clair` (services/programmations.py). */
export function joursEnClair(jours: string): string {
  if (jours === '1234567') return 'tous les jours';
  if (jours === '12345') return 'du lundi au vendredi';
  const noms = [...jours].map((jour) => NOMS[Number(jour) - 1]);
  return `le ${noms.length > 1 ? `${noms.slice(0, -1).join(', ')} et ${noms.at(-1)}` : noms[0]}`;
}
