/**
 * Saisies en cours qui retiennent une sortie de vue (B-978, cycle 11, 23/09/2026).
 *
 * Avec un formulaire Tâche ou Rendez-vous modifié, le « Retour » d'en-tête de
 * la vue et le rail refermaient la vue et jetaient la saisie sans question :
 * seuls Échap et le « Retour » du formulaire passaient par elle. Un
 * formulaire modifié s'inscrit ici ; la coque consulte le registre avant de
 * quitter une vue. Le formulaire le plus récent décide : s'il est modifié, il
 * pose sa question et la sortie est retenue.
 */

type Garde = () => boolean;

interface Inscription {
  garde: Garde;
  /** Où vit le formulaire ; inconnu = il compte partout. */
  racine?: () => Element | null;
}

const gardes: Inscription[] = [];

/**
 * Inscrit un formulaire ; la garde rend vrai si elle retient la sortie.
 * `racine` dit où il vit, pour qu'une sortie qui ne le démonte pas ne
 * l'interroge pas (THÉRÈSE 0.90, Q8 de Ludo : seul le volet compte quand on
 * change la vue du volet).
 */
export function inscrireSaisieEnCours(garde: Garde, racine?: () => Element | null): () => void {
  const inscription: Inscription = { garde, racine };
  gardes.push(inscription);
  return () => {
    const i = gardes.lastIndexOf(inscription);
    if (i !== -1) gardes.splice(i, 1);
  };
}

/**
 * Vrai si un formulaire retient la sortie, par exemple pour confirmer un
 * abandon. Avec `dansLaZone`, seules les saisies de cette zone sont
 * interrogées ; une saisie dont la place est inconnue l'est toujours (une
 * modale de saisie, par exemple : mieux vaut une question de trop qu'une
 * saisie perdue).
 */
export function sortieRetenueParUneSaisie(dansLaZone?: (racine: Element) => boolean): boolean {
  for (let i = gardes.length - 1; i >= 0; i -= 1) {
    const { garde, racine } = gardes[i];
    if (dansLaZone) {
      const ou = racine?.() ?? null;
      if (ou && !dansLaZone(ou)) continue;
    }
    if (garde()) return true;
  }
  return false;
}

/** Réinitialise le registre (tests uniquement). */
export function _viderSaisiesEnCours(): void {
  gardes.length = 0;
}
