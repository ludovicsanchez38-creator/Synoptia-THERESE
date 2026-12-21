import type { EnvoiRetrouve } from '../services/api/suiviReponses';

/** Le dernier mail envoyé à la personne nommée ; sans nom, le dernier mail envoyé. */
export function envoiVise(envois: EnvoiRetrouve[], destinataire: string | null | undefined): EnvoiRetrouve | null {
  if (!destinataire) return envois[0] ?? null;
  const mots = destinataire.toLowerCase().split(/\s+/).filter((mot) => !/^(?:m\.?|mme|mlle|monsieur|madame)$/.test(mot));
  return envois.find((envoi) => envoi.destinataires.some((adresse) => mots.every((mot) => adresse.toLowerCase().includes(mot)))) ?? null;
}
