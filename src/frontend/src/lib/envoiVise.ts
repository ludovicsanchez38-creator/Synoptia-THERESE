import type { EnvoiRetrouve } from '../services/api/suiviReponses';

/** Le dernier mail envoyé à la personne nommée ; sans nom, le dernier mail envoyé. */
export function envoiVise(envois: EnvoiRetrouve[], destinataire: string | null | undefined): EnvoiRetrouve | null {
  if (!destinataire) return envois[0] ?? null;
  if (destinataire.includes('@')) {
    return envois.find(({ destinataires }) => destinataires.some((adresse) => adresse.toLowerCase() === destinataire.toLowerCase())) ?? null;
  }
  const mots = motsDuNom(destinataire);
  return mots.length ? envois.find(({ destinataires }) => destinataires.some((adresse) => nomme(adresse, mots))) ?? null : null;
}

/** Jumeaux de `mots_du_nom` et `nomme` (services/suivi_reponses.py). */
function motsDuNom(nom: string): string[] {
  return nom.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().split(/[^a-z0-9]+/)
    .filter((mot) => mot && !/^(?:m|mme|mlle|monsieur|madame)$/.test(mot));
}

function nomme(adresse: string, mots: string[]): boolean {
  const local = adresse.toLowerCase().split('@')[0];
  const morceaux = motsDuNom(adresse);
  return mots.every((mot) => morceaux.includes(mot) || (mot.length >= 4 && local.includes(mot)));
}
