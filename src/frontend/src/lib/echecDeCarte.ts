import { lireLesCartesEnAttente } from '../services/api/cartesEnAttente';
import { ApiError } from '../services/api/core';

/**
 * 0.94 (relecture des pannes) : la personne a dit oui, et la réponse du moteur
 * n'est pas arrivée. « Erreur lors de l'action : Impossible de contacter le
 * serveur » ne disait pas si le mail était parti, et la carte s'effaçait de
 * l'écran même quand le moteur la gardait. La phrase suit ce que le moteur sait.
 */

/** Vrai si le moteur garde encore la carte, faux s'il ne l'a plus, null s'il ne répond pas. */
export async function carteEncoreEnAttente(confirmationId: string, conversationId: string): Promise<boolean | null> {
  try {
    const cartes = await lireLesCartesEnAttente(conversationId);
    return cartes.some((carte) => carte.confirmation_id === confirmationId);
  } catch {
    return null;
  }
}

function estUneCoupure(erreur: unknown): boolean {
  const nom = (erreur as { name?: string } | null)?.name;
  return erreur instanceof TypeError || nom === 'AbortError' || nom === 'TimeoutError'
    || (erreur instanceof ApiError && erreur.status === 0);
}

export const MOTEUR_MUET = 'THÉRÈSE ne répond plus : je ne sais pas si cette action est faite. '
  + 'Attends qu’elle revienne ou rouvre-la, puis reviens dans cette conversation : elle te le dira.';
export const REPONSE_PERDUE = 'La réponse s’est perdue en route, et cette action n’attend plus : elle est peut-être faite. '
  + 'Vérifie avant de me la redemander.';
export const RIEN_FAIT = 'Rien n’a été fait : la carte t’attend toujours. Accepte-la de nouveau.';

/** Ce que la personne lit quand son oui n'a pas eu de réponse. Les phrases du moteur passent telles quelles. */
export function phraseDEchec(erreur: unknown, encoreLa: boolean | null): string {
  const incident = estUneCoupure(erreur) || (erreur instanceof ApiError && erreur.status >= 500 && erreur.status !== 503);
  if (!incident) return erreur instanceof Error && erreur.message ? erreur.message : REPONSE_PERDUE;
  if (encoreLa === null) return MOTEUR_MUET;
  return encoreLa ? RIEN_FAIT : REPONSE_PERDUE;
}
