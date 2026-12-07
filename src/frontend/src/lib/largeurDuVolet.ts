/**
 * 0.91, point 17 ter : la largeur du volet de droite (Mail, Agenda, Clients,
 * Décision, Fichiers), réglée par sa poignée et gardée d'une session à l'autre.
 *
 * Elle vit dans une variable CSS posée sur la racine du document : les trois
 * montages du volet (`VoletDeVue`, le panneau de la coque, le volet Décision)
 * lisent la même classe (`classeDuCadre`), sans que la largeur passe par leurs
 * propriétés. Sans réglage, la variable est absente et la classe retombe sur
 * la largeur de la 0.90, `min(720px, 50%)`.
 */

export const CLE_LARGEUR_DU_VOLET = 'therese-largeur-du-volet';
export const VARIABLE_LARGEUR_DU_VOLET = '--largeur-du-volet';
/** Le `min-w-[420px]` du cadre de la 0.90 : sous cette largeur, les vues se tassent. */
export const LARGEUR_MIN_DU_VOLET = 420;
/** Ce que le volet laisse au moins à la conversation, dans la rangée qui les porte. */
export const LARGEUR_MIN_DE_LA_CONVERSATION = 480;
/** Un appui sur une flèche ; avec Maj, quatre fois plus. */
export const PAS_DU_CLAVIER = 16;

export function largeurMaxDuVolet(largeurDeLaRangee: number): number {
  return Math.max(LARGEUR_MIN_DU_VOLET, Math.round(largeurDeLaRangee) - LARGEUR_MIN_DE_LA_CONVERSATION);
}

export function bornerLargeurDuVolet(largeur: number, largeurDeLaRangee: number): number {
  return Math.min(largeurMaxDuVolet(largeurDeLaRangee), Math.max(LARGEUR_MIN_DU_VOLET, Math.round(largeur)));
}

export function lireLargeurDuVolet(): number | null {
  try {
    const brut = localStorage.getItem(CLE_LARGEUR_DU_VOLET);
    if (brut === null) return null;
    const largeur = Number(brut);
    return Number.isFinite(largeur) && largeur > 0 ? Math.round(largeur) : null;
  } catch {
    return null;
  }
}

/** `null` efface le réglage : le volet reprend la largeur de la 0.90. */
export function ecrireLargeurDuVolet(largeur: number | null): void {
  try {
    if (largeur === null) localStorage.removeItem(CLE_LARGEUR_DU_VOLET);
    else localStorage.setItem(CLE_LARGEUR_DU_VOLET, String(Math.round(largeur)));
  } catch {
    // Stockage refusé (navigation privée) : le réglage vaut pour la session.
  }
}

/** Pose (ou retire) la largeur sur la racine du document, lue par le cadre du volet. */
export function appliquerLargeurDuVolet(largeur: number | null): void {
  const racine = document.documentElement.style;
  if (largeur === null) racine.removeProperty(VARIABLE_LARGEUR_DU_VOLET);
  else racine.setProperty(VARIABLE_LARGEUR_DU_VOLET, `${Math.round(largeur)}px`);
}
