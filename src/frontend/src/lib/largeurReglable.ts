/**
 * 0.91, point 17 ter : une largeur réglée à la poignée et gardée d'une session
 * à l'autre, pour le volet de droite et la barre de gauche.
 *
 * La largeur vit dans une variable CSS posée sur la racine du document : le
 * cadre la lit dans sa classe, avec en repli la largeur de la 0.90. Sans
 * réglage, la variable est absente et rien ne change à l'écran.
 */

export interface ReglageDeLargeur {
  /** Clé du stockage local. */
  cle: string;
  /** Variable CSS lue par la classe du cadre. */
  variable: string;
  /** Sous cette largeur, le cadre se tasse. */
  min: number;
  /** Largeur maximale absolue, s'il y en a une. */
  maxFixe?: number;
  /** Ce que le cadre laisse au moins au reste de sa rangée (la conversation). */
  laisseALaRangee?: number;
  /** Bord du cadre qui porte la poignée : aller vers l'extérieur élargit. */
  bord: 'gauche' | 'droite';
  /** Le cadre que la poignée règle, cherché depuis elle. */
  selecteurDuCadre: string;
  /** Nom accessible de la poignée. */
  libelle: string;
}

/** Le volet de droite (Mail, Agenda, Clients, Décision, Fichiers). */
export const REGLAGE_DU_VOLET: ReglageDeLargeur = {
  cle: 'therese-largeur-du-volet',
  variable: '--largeur-du-volet',
  // Le `min-w-[420px]` du cadre de la 0.90.
  min: 420,
  laisseALaRangee: 480,
  bord: 'gauche',
  selecteurDuCadre: 'aside',
  libelle: 'Largeur du volet',
};

/** La barre de gauche, dépliée (240 px en 0.90). */
export const REGLAGE_DE_LA_BARRE: ReglageDeLargeur = {
  cle: 'therese-largeur-de-la-barre',
  variable: '--largeur-de-la-barre',
  min: 200,
  maxFixe: 400,
  bord: 'droite',
  selecteurDuCadre: 'nav',
  libelle: 'Largeur de la barre latérale',
};

/** Un appui sur une flèche ; avec Maj, quatre fois plus. */
export const PAS_DU_CLAVIER = 16;

export function largeurMax(reglage: ReglageDeLargeur, largeurDeLaRangee: number): number {
  let max = reglage.maxFixe ?? Number.POSITIVE_INFINITY;
  if (reglage.laisseALaRangee !== undefined) {
    max = Math.min(max, Math.round(largeurDeLaRangee) - reglage.laisseALaRangee);
  }
  return Math.max(reglage.min, max);
}

export function bornerLargeur(reglage: ReglageDeLargeur, largeur: number, largeurDeLaRangee: number): number {
  return Math.min(largeurMax(reglage, largeurDeLaRangee), Math.max(reglage.min, Math.round(largeur)));
}

export function lireLargeur(reglage: ReglageDeLargeur): number | null {
  try {
    const brut = localStorage.getItem(reglage.cle);
    if (brut === null || brut === undefined) return null;
    const largeur = Number(brut);
    return Number.isFinite(largeur) && largeur > 0 ? Math.round(largeur) : null;
  } catch {
    return null;
  }
}

/** `null` efface le réglage : le cadre reprend la largeur de la 0.90. */
export function ecrireLargeur(reglage: ReglageDeLargeur, largeur: number | null): void {
  try {
    if (largeur === null) localStorage.removeItem(reglage.cle);
    else localStorage.setItem(reglage.cle, String(Math.round(largeur)));
  } catch {
    // Stockage refusé (navigation privée) : le réglage vaut pour la session.
  }
}

/** Pose (ou retire) la largeur sur la racine du document. */
export function appliquerLargeur(reglage: ReglageDeLargeur, largeur: number | null): void {
  const racine = document.documentElement.style;
  if (largeur === null) racine.removeProperty(reglage.variable);
  else racine.setProperty(reglage.variable, `${Math.round(largeur)}px`);
}
