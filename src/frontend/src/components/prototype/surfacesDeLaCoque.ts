/**
 * THÉRÈSE 0.90, lot 1 : l'état UNIQUE des surfaces de la coque.
 *
 * Jusqu'à la 0.89, la coque tenait ses surfaces dans huit booléens locaux
 * (`chatOpen`, `embeddedView`, `canvasOpen` et un drapeau par outil) qui
 * pouvaient se contredire : un outil et un parcours « ouverts » ensemble, dont
 * un seul s'affichait par l'ordre d'une chaîne de ternaires. Ce module les
 * remplace par une seule valeur, et par des transitions nommées : chaque geste
 * de la coque dit ce qu'il fait de la colonne et de la droite.
 *
 * Deux zones et un mode :
 * - la COLONNE : l'accueil, la conversation, ou une page (Tâches, Factures…) ;
 * - la DROITE : rien, le volet (une des cinq vues des boutons du haut), le
 *   panneau d'un parcours, ou un outil. Une seule chose à la fois (choix q2 de
 *   Ludo, 05/12/2026) : ouvrir l'une remplace l'autre, la dernière demandée
 *   s'affiche ;
 * - AGRANDI : le volet occupe toute la zone, la colonne est masquée.
 *
 * La barre repliée n'est pas ici : c'est une préférence, rangée dans
 * `personalisationStore` (elle survit au redémarrage).
 *
 * Ce que désigne `navigationStore.activeView` (lot 3) : la vue que
 * l'utilisateur a ouverte en dernier, qu'elle vive dans la colonne (page) ou
 * dans le volet (Mail = `email`, Agenda = `calendar`, Clients = `crm` ou
 * `memory` selon l'onglet, Fichiers = `files`). Tant que le volet montre une
 * de ces vues, `activeView` la désigne ; le fermer rend la main à la pile
 * (`goBack`), qui retrouve la page ou la conversation d'en dessous. Décision
 * n'est pas une `AppView` : le volet Décision ne touche pas à la pile.
 */
import type { AppView } from '../../stores/navigationStore';

/** Les cinq boutons du haut, dans leur ordre d'affichage (Ctrl+1 à Ctrl+5). */
export const VUES_DU_VOLET = ['email', 'calendar', 'crm', 'board', 'files'] as const;
export type VueDuVolet = (typeof VUES_DU_VOLET)[number];

/** Le volet Clients a deux onglets, qui correspondent à deux vues de la 0.89. */
export type OngletClients = 'pipeline' | 'contacts';

export type OutilDeDroite = 'calculator' | 'deliverables' | 'images' | 'follow-ups' | 'voice';

export type VueDeColonne = Exclude<AppView, 'chat'>;

export type Colonne =
  | { type: 'accueil' }
  | { type: 'conversation' }
  | { type: 'page'; vue: VueDeColonne };

export type Droite =
  | null
  /** Le panneau du parcours courant (Écrire, Retrouver, Préparer…). */
  | { type: 'parcours' }
  | { type: 'outil'; outil: OutilDeDroite }
  | { type: 'volet'; vue: VueDuVolet };

export interface EtatDesSurfaces {
  colonne: Colonne;
  droite: Droite;
  agrandi: boolean;
}

export const ACCUEIL: Colonne = { type: 'accueil' };

export function etatInitial(parcoursOuvert: boolean): EtatDesSurfaces {
  return { colonne: ACCUEIL, droite: parcoursOuvert ? { type: 'parcours' } : null, agrandi: false };
}

// ---------------------------------------------------------------------------
// Lectures
// ---------------------------------------------------------------------------

export function pageAffichee(etat: EtatDesSurfaces): VueDeColonne | null {
  return etat.colonne.type === 'page' ? etat.colonne.vue : null;
}

export function conversationOuverte(etat: EtatDesSurfaces): boolean {
  return etat.colonne.type === 'conversation';
}

export function outilOuvert(etat: EtatDesSurfaces, outil: OutilDeDroite): boolean {
  return etat.droite?.type === 'outil' && etat.droite.outil === outil;
}

export function voletAffiche(etat: EtatDesSurfaces): VueDuVolet | null {
  return etat.droite?.type === 'volet' ? etat.droite.vue : null;
}

/** Quelque chose occupe la droite (ce que la 0.89 appelait `canvasOpen`). */
export function droiteOccupee(etat: EtatDesSurfaces): boolean {
  return etat.droite !== null;
}

// ---------------------------------------------------------------------------
// Transitions de la colonne
// ---------------------------------------------------------------------------

/**
 * Ouvrir la conversation. Les outils cèdent la place ; le panneau d'un
 * parcours reste à côté quand la fenêtre le permet (entrée 9 de la 0.53 :
 * poser une question sur un message ne doit pas fermer le message), et se
 * ferme sous le seuil, où il recouvrirait la conversation qu'on ouvre.
 */
export function ouvrirLaConversation(etat: EtatDesSurfaces, coteACote: boolean): EtatDesSurfaces {
  let droite: Droite = etat.droite;
  if (droite?.type === 'outil') droite = coteACote ? { type: 'parcours' } : null;
  else if (droite?.type === 'parcours' && !coteACote) droite = null;
  return { ...etat, colonne: { type: 'conversation' }, droite };
}

export function fermerLaConversation(etat: EtatDesSurfaces): EtatDesSurfaces {
  if (etat.colonne.type !== 'conversation') return etat;
  return { ...etat, colonne: ACCUEIL };
}

/**
 * Ouvrir une page dans la colonne : elle remplace l'accueil ou la
 * conversation. Parcours et outils se ferment (comme en 0.89) ; le volet,
 * lui, reste (lot 3 : la colonne et le volet sont indépendants).
 */
export function ouvrirUnePage(etat: EtatDesSurfaces, vue: VueDeColonne): EtatDesSurfaces {
  const droite = etat.droite?.type === 'volet' ? etat.droite : null;
  return { ...etat, colonne: { type: 'page', vue }, droite, agrandi: droite ? etat.agrandi : false };
}

/** Fermer la page affichée (Retour, Échap) : la colonne revient à l'accueil. */
export function fermerLaPage(etat: EtatDesSurfaces): EtatDesSurfaces {
  if (etat.colonne.type !== 'page') return etat;
  return { ...etat, colonne: ACCUEIL };
}

/**
 * Le store de navigation est revenu à « aucune vue » : la colonne montre
 * l'accueil, le panneau du parcours se ferme. Un outil ouvert reste (0.89).
 */
export function retourParLeStore(etat: EtatDesSurfaces): EtatDesSurfaces {
  const droite = etat.droite?.type === 'outil' ? etat.droite : null;
  return { ...etat, colonne: ACCUEIL, droite, agrandi: false };
}

/** « Accueil » : tout se range, la colonne montre l'accueil. */
export function rangerPourLAccueil(etat: EtatDesSurfaces): EtatDesSurfaces {
  return { ...etat, colonne: ACCUEIL, droite: null, agrandi: false };
}

// ---------------------------------------------------------------------------
// Transitions de la droite
// ---------------------------------------------------------------------------

export function ouvrirLeParcours(etat: EtatDesSurfaces): EtatDesSurfaces {
  return { ...etat, droite: { type: 'parcours' }, agrandi: false };
}

export function ouvrirUnOutil(etat: EtatDesSurfaces, outil: OutilDeDroite): EtatDesSurfaces {
  return { ...etat, droite: { type: 'outil', outil }, agrandi: false };
}

export function ouvrirLeVolet(etat: EtatDesSurfaces, vue: VueDuVolet): EtatDesSurfaces {
  const memeVue = etat.droite?.type === 'volet' && etat.droite.vue === vue;
  return { ...etat, droite: { type: 'volet', vue }, agrandi: memeVue ? etat.agrandi : false };
}

/** Fermer ce qui occupe la droite, quel qu'il soit. */
export function fermerLaDroite(etat: EtatDesSurfaces): EtatDesSurfaces {
  if (etat.droite === null && !etat.agrandi) return etat;
  return { ...etat, droite: null, agrandi: false };
}

/** Fermer un outil précis, s'il est celui qui est ouvert. */
export function fermerLOutil(etat: EtatDesSurfaces, outil: OutilDeDroite): EtatDesSurfaces {
  return outilOuvert(etat, outil) ? fermerLaDroite(etat) : etat;
}

/** Fermer les outils (et eux seuls) : un parcours ou le volet restent. */
export function fermerLesOutils(etat: EtatDesSurfaces): EtatDesSurfaces {
  return etat.droite?.type === 'outil' ? fermerLaDroite(etat) : etat;
}

/** Fermer le panneau du parcours (et lui seul). */
export function fermerLeParcours(etat: EtatDesSurfaces): EtatDesSurfaces {
  return etat.droite?.type === 'parcours' ? fermerLaDroite(etat) : etat;
}

export function fermerLeVolet(etat: EtatDesSurfaces): EtatDesSurfaces {
  return etat.droite?.type === 'volet' ? fermerLaDroite(etat) : etat;
}

export function basculerAgrandi(etat: EtatDesSurfaces): EtatDesSurfaces {
  if (etat.droite === null) return etat;
  return { ...etat, agrandi: !etat.agrandi };
}
