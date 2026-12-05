/**
 * Q6 de la carte des personas (Ludo, 05/12 à 19h10) : les rubriques sont
 * dépliées au premier lancement seulement, puis repliées (Q10 de 15h53).
 *
 * Sonia (première fois) et Patrick cherchaient Devis et factures sous
 * « Rubriques », replié. Au tout premier lancement, le groupe s'ouvre pour
 * montrer ce qu'il contient ; aux lancements suivants, il reste replié.
 *
 * La réponse est calculée une fois par session : un remontage de la barre
 * dans la même session ne la change pas. `getItem` rend `null` quand la clé
 * manque ; toute autre valeur compte comme « déjà vu ». Un stockage qui
 * refuse (navigation privée) garde le repli de Q10.
 */
export const CLE_PREMIER_LANCEMENT = 'therese:rubriques-premier-lancement';

let reponseDeLaSession: boolean | undefined;

export function rubriquesDeplieesAuLancement(): boolean {
  if (reponseDeLaSession !== undefined) return reponseDeLaSession;
  let premier = false;
  try {
    premier = window.localStorage.getItem(CLE_PREMIER_LANCEMENT) === null;
    if (premier) window.localStorage.setItem(CLE_PREMIER_LANCEMENT, 'vu');
  } catch {
    premier = false;
  }
  reponseDeLaSession = premier;
  return premier;
}

/** Pour les essais : oublier la réponse de la session. */
export function _oublierLePremierLancement(): void {
  reponseDeLaSession = undefined;
}
