/** 0.93 : « notes.md », « plan.pdf » et 2 autres documents ; « un document » à défaut de nom. */
export function nommerLesDocuments(brut: unknown): string {
  const noms = Array.isArray(brut) ? brut.filter((n): n is string => typeof n === 'string' && n !== '').map((n) => `« ${n} »`) : [];
  if (noms.length === 0) return 'un document';
  const montres = noms.length > 3 ? noms.slice(0, 2) : noms;
  const reste = noms.length - montres.length;
  const parties = reste > 0 ? [...montres, `${reste} autres documents`] : montres;
  return parties.length === 1 ? parties[0] : `${parties.slice(0, -1).join(', ')} et ${parties[parties.length - 1]}`;
}
