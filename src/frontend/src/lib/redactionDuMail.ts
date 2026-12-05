import { create } from 'zustand';

/**
 * Q1 de la carte des personas (Ludo, 05/12 à 19h10) : l'onglet Rédaction du
 * volet Mail porte le formulaire d'envoi (`EmailCompose`). Ce module relie le
 * formulaire, la Boîte et la coque, sans passer par le registre général des
 * saisies : la Rédaction gardée ne se perd ni quand la colonne change ni
 * quand le volet montre une autre vue, elle n'a donc rien à y retenir.
 */

/** La Boîte demande la Rédaction (Nouveau message, Répondre, Reprendre…). */
export const useDemandeDeRedaction = create<{ numero: number }>(() => ({ numero: 0 }));

export function demanderLaRedaction(): void {
  useDemandeDeRedaction.setState((etat) => ({ numero: etat.numero + 1 }));
}

/** Fermer la Rédaction : le formulaire pose « Abandonner ce brouillon ? » s'il a du contenu. */
let questionDAbandon: (() => boolean) | null = null;

export function inscrireLaQuestionDAbandon(question: () => boolean): () => void {
  questionDAbandon = question;
  return () => {
    if (questionDAbandon === question) questionDAbandon = null;
  };
}

export function abandonRetenuParLaRedaction(): boolean {
  return questionDAbandon?.() ?? false;
}

/**
 * Un autre parcours démonte la Rédaction sans la fermer : la composition reste
 * dans le store, les pièces jointes (des fichiers) attendent ici son retour.
 */
let piecesGardees: File[] | null = null;

export function garderLesPieces(pieces: File[] | null): void {
  piecesGardees = pieces && pieces.length ? pieces : null;
}

export function reprendreLesPieces(): File[] | null {
  const pieces = piecesGardees;
  piecesGardees = null;
  return pieces;
}
