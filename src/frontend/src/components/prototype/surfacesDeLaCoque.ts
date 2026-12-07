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
 * Ce que désigne `navigationStore.activeView` (tranché au lot 3) : ce que
 * montre la COLONNE, et elle seule (une page, `chat`, ou `null` pour
 * l'accueil). Les vues du volet (`email`, `calendar`, `crm`, `memory`,
 * `files`) n'y restent jamais : les demander au store (palette, accueil,
 * raccourci, lien) ouvre le volet, puis le store revient aussitôt à l'écran
 * de la colonne. Le volet est À CÔTÉ du chemin, pas une étape : « Retour » et
 * la pile ne parcourent que la colonne, et fermer le volet ne touche pas à la
 * pile. Décision n'a jamais été une `AppView`.
 *
 * Premier choix écrit au lot 1, abandonné : `activeView` aurait désigné la
 * dernière vue ouverte, volet compris, et la fermeture du volet aurait fait
 * `goBack`. Mais un `goBack` ramène l'écran d'avant, pas forcément celui de
 * la colonne : fermer Mail depuis une conversation rendait l'accueil, et
 * passer de l'Agenda à Mail empilait l'Agenda, que « Retour » rouvrait.
 */
import type { AppView } from '../../stores/navigationStore';
import { isMacPlatform } from '../../lib/platform';
import type { ModuleInterface } from '../../lib/modulesInterface';

/** Les cinq boutons du haut, dans leur ordre d'affichage (Ctrl+1 à Ctrl+5). */
export const VUES_DU_VOLET = ['email', 'calendar', 'crm', 'board', 'files'] as const;
export type VueDuVolet = (typeof VUES_DU_VOLET)[number];

/** Le nom du bouton, partout (q3 de la carte 05). */
export const LIBELLES_DU_VOLET: Record<VueDuVolet, string> = {
  email: 'Mail',
  calendar: 'Agenda',
  crm: 'Clients',
  board: 'Décision',
  files: 'Fichiers',
};

/** Le raccourci d'un bouton : Ctrl+1 à Ctrl+5 (⌘ sur Mac), dans l'ordre d'affichage. */
export function raccourciDuVolet(vue: VueDuVolet): string {
  return `${isMacPlatform() ? '⌘' : 'Ctrl+'}${VUES_DU_VOLET.indexOf(vue) + 1}`;
}

/** Q3 des personas (05/12) : le raccourci d'Agrandir et Réduire, tel qu'on l'affiche. */
export function raccourciAgrandir(): string {
  return isMacPlatform() ? '⌘⇧↵' : 'Ctrl+Maj+Entrée';
}

/** Q3 des personas (05/12) : le raccourci qui replie ou déplie la barre. */
export function raccourciDeLaBarre(): string {
  return isMacPlatform() ? '⌘⇧S' : 'Ctrl+Maj+S';
}

/** La largeur du cadre : à côté de la colonne, ou toute la zone. */
/**
 * 0.91 (17 ter) : le cadre de la barre de gauche. Dépliée, elle lit la largeur
 * choisie à sa poignée (`lib/largeurReglable`, `REGLAGE_DE_LA_BARRE`), avec en
 * repli les 240 px (`w-60`) de la 0.90 ; `relative` porte la poignée. Repliée,
 * elle garde ses 56 px.
 */
export function classeDeLaBarre(repliee: boolean): string {
  return `relative flex shrink-0 flex-col border-r border-border bg-surface py-2 transition-[width] duration-200 ${
    repliee ? 'w-14 items-center px-2' : 'w-[var(--largeur-de-la-barre,15rem)] px-2'
  }`;
}

export function classeDuCadre(plein: boolean): string {
  return plein
    ? 'relative flex h-full min-w-0 flex-1 flex-col overflow-hidden bg-bg'
    // 0.91 (17 ter) : la largeur choisie à la poignée (`lib/largeurDuVolet`),
    // la largeur de la 0.90 sans réglage ; jamais plus que la rangée moins la
    // conversation (480 px), jamais moins de 420 px.
    : 'relative flex h-full w-[var(--largeur-du-volet,min(720px,50%))] max-w-[calc(100%-480px)] min-w-[420px] shrink-0 flex-col overflow-hidden border-l border-border bg-bg';
}

/**
 * Le volet Clients : une seule rangée d'onglets (lot 4). Pipeline, Activités et
 * Pont Odoo sont les trois onglets internes de la vue Pipeline de la 0.89 ;
 * Contacts est sa vue Contacts. Une seule rangée au lieu de deux.
 */
export type OngletClients = 'pipeline' | 'contacts' | 'activites' | 'odoo';
export const ONGLETS_CLIENTS: readonly OngletClients[] = ['pipeline', 'contacts', 'activites', 'odoo'];
export const LIBELLES_DES_ONGLETS_CLIENTS: Record<OngletClients, string> = {
  pipeline: 'Pipeline',
  contacts: 'Contacts',
  activites: 'Activités',
  odoo: 'Pont Odoo',
};
/** L'onglet interne de la vue Pipeline (`crmStore.activeTab`) qui répond à chaque onglet du volet. */
export type OngletDuCRM = 'pipeline' | 'activities' | 'odoo';
export const ONGLET_DU_CRM: Record<Exclude<OngletClients, 'contacts'>, OngletDuCRM> = {
  pipeline: 'pipeline',
  activites: 'activities',
  odoo: 'odoo',
};
export function ongletClientsDuCRM(onglet: OngletDuCRM): OngletClients {
  return onglet === 'activities' ? 'activites' : onglet;
}

/**
 * Les modules de l'interface (Paramètres > Affichage) derrière chaque bouton.
 * Un module masqué l'était dans la 0.89 (carte, palette) : il l'est aussi ici.
 * Clients reste tant qu'un de ses deux onglets est visible.
 */
const MODULES_DU_VOLET: Record<VueDuVolet, readonly ModuleInterface[]> = {
  email: ['email'],
  calendar: ['calendar'],
  crm: ['crm', 'contacts-memory'],
  board: ['decision-board'],
  files: ['files-rag'],
};
const MODULE_DE_L_ONGLET: Record<OngletClients, ModuleInterface> = {
  pipeline: 'crm', contacts: 'contacts-memory', activites: 'crm', odoo: 'crm',
};

export function vueDuVoletVisible(vue: VueDuVolet, modulesMasques: readonly ModuleInterface[]): boolean {
  return MODULES_DU_VOLET[vue].some((module) => !modulesMasques.includes(module));
}

export function ongletsClientsVisibles(modulesMasques: readonly ModuleInterface[]): OngletClients[] {
  return ONGLETS_CLIENTS.filter((onglet) => !modulesMasques.includes(MODULE_DE_L_ONGLET[onglet]));
}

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
  // 0.90 : sous le seuil, le volet est en pleine page ; il cède la place à la
  // conversation qu'on ouvre, comme le parcours.
  else if ((droite?.type === 'parcours' || droite?.type === 'volet') && !coteACote) droite = null;
  return { ...etat, colonne: { type: 'conversation' }, droite, agrandi: false };
}

export function fermerLaConversation(etat: EtatDesSurfaces): EtatDesSurfaces {
  if (etat.colonne.type !== 'conversation') return etat;
  return { ...etat, colonne: ACCUEIL };
}

/**
 * Ouvrir une page dans la colonne : elle remplace l'accueil ou la
 * conversation. Parcours et outils se ferment (comme en 0.89) ; le volet,
 * lui, reste à côté quand la fenêtre le permet (lot 3 : la colonne et le
 * volet sont indépendants), et cède la place sous le seuil.
 */
export function ouvrirUnePage(etat: EtatDesSurfaces, vue: VueDeColonne, coteACote = true): EtatDesSurfaces {
  const droite = etat.droite?.type === 'volet' && coteACote ? etat.droite : null;
  // Une page qu'on ouvre doit se voir : le volet quitte le mode agrandi.
  return { ...etat, colonne: { type: 'page', vue }, droite, agrandi: false };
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

/** Q7 de Ludo (05/12) : les deux onglets du volet Mail, Rédaction et Boîte. */
export type OngletDuMail = 'redaction' | 'boite';
export const ONGLETS_DU_MAIL: readonly { id: OngletDuMail; libelle: string }[] = [
  { id: 'redaction', libelle: 'Rédaction' },
  { id: 'boite', libelle: 'Boîte' },
];
