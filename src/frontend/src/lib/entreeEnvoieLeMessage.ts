/**
 * Plan 0.91, point 13 : une Entrée = un envoi.
 *
 * Une seule règle pour les deux saisies qui envoient un message à Thérèse
 * (l'accueil de la coque et le composeur de la conversation) :
 * - Maj+Entrée garde le retour à la ligne ;
 * - l'Entrée qui valide une composition (méthode de saisie, accents composés
 *   sous WebKit, où `isComposing` est déjà faux mais `keyCode` vaut 229)
 *   appartient à la composition ;
 * - une Entrée maintenue (répétition automatique du clavier) n'envoie pas une
 *   seconde fois : le focus passe de l'accueil à la conversation pendant que
 *   la touche est encore enfoncée.
 */
interface ToucheClavier {
  key: string;
  shiftKey: boolean;
  repeat?: boolean;
  keyCode?: number;
  nativeEvent?: { isComposing?: boolean };
}

export function entreeEnvoieLeMessage(e: ToucheClavier): boolean {
  if (e.key !== 'Enter' || e.shiftKey) return false;
  if (e.nativeEvent?.isComposing || e.keyCode === 229) return false;
  return !e.repeat;
}
