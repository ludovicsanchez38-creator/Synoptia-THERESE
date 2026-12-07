/**
 * 0.91, point 17 ter : la largeur du volet de droite (Mail, Agenda, Clients,
 * Décision, Fichiers), réglée par sa poignée et gardée d'une session à l'autre.
 *
 * Les trois montages du volet (`VoletDeVue`, le panneau de la coque, le volet
 * Décision) lisent la même classe (`classeDuCadre`), qui lit la variable CSS
 * de `REGLAGE_DU_VOLET` avec en repli la largeur de la 0.90, `min(720px, 50%)`.
 * Mécanique commune avec la barre de gauche : `largeurReglable.ts`.
 */
import {
  appliquerLargeur,
  bornerLargeur,
  ecrireLargeur,
  largeurMax,
  lireLargeur,
  REGLAGE_DU_VOLET,
} from './largeurReglable';

export { PAS_DU_CLAVIER } from './largeurReglable';

export const CLE_LARGEUR_DU_VOLET = REGLAGE_DU_VOLET.cle;
export const VARIABLE_LARGEUR_DU_VOLET = REGLAGE_DU_VOLET.variable;
export const LARGEUR_MIN_DU_VOLET = REGLAGE_DU_VOLET.min;
export const LARGEUR_MIN_DE_LA_CONVERSATION = REGLAGE_DU_VOLET.laisseALaRangee ?? 480;

export const largeurMaxDuVolet = (rangee: number) => largeurMax(REGLAGE_DU_VOLET, rangee);
export const bornerLargeurDuVolet = (largeur: number, rangee: number) => bornerLargeur(REGLAGE_DU_VOLET, largeur, rangee);
export const lireLargeurDuVolet = () => lireLargeur(REGLAGE_DU_VOLET);
export const ecrireLargeurDuVolet = (largeur: number | null) => ecrireLargeur(REGLAGE_DU_VOLET, largeur);
export const appliquerLargeurDuVolet = (largeur: number | null) => appliquerLargeur(REGLAGE_DU_VOLET, largeur);
