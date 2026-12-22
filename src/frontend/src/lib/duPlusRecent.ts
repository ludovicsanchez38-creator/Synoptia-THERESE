/**
 * Les mails du plus récent au plus ancien. Le serveur les rend par numéro : après
 * une migration ou un message remis dans la boîte, ce n'est plus l'ordre des dates.
 * Un mail sans date lisible reste à sa place dans la liste du serveur.
 */
export function duPlusRecent<T extends { date?: string | null }>(mails: T[]): T[] {
  const dates = mails.map((mail) => Date.parse(mail.date ?? ''));
  const rangs = mails.map((_, rang) => rang).filter((rang) => !Number.isNaN(dates[rang]));
  const tries = [...rangs].sort((a, b) => dates[b] - dates[a] || a - b);
  const places = new Map(rangs.map((rang, i) => [rang, tries[i]]));
  return mails.map((_, rang) => mails[places.get(rang) ?? rang]);
}
