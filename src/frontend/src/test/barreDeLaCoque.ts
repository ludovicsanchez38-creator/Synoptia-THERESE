/**
 * THÉRÈSE 0.90 : gestes d'essai sur la barre de gauche.
 *
 * Le rail de la 0.89 est devenu une barre (choix q3 de Ludo) et « Plus
 * d'outils » une rubrique Outils repliée par défaut (q1, q4), au bas de
 * laquelle « Tout le catalogue » ouvre l'ancienne fenêtre des capacités.
 */
import { fireEvent, screen } from '@testing-library/react';

function deplier(id: string, nom: string): void {
  const groupe = document.querySelector<HTMLButtonElement>(`[data-entree="groupe:${id}"]`);
  if (!groupe) throw new Error(`${nom} introuvable dans la barre de gauche`);
  if (groupe.getAttribute('aria-expanded') !== 'true') fireEvent.click(groupe);
}

/** Déplie la rubrique Outils (repliée par défaut). */
export function deplierLesOutils(): void {
  deplier('outils', 'Rubrique Outils');
}

/** Déplie les rubriques, Projets à Connecteurs (repliées par défaut, Q10 du 05/12). */
export function deplierLesRubriques(): void {
  deplier('rubriques', 'Groupe Rubriques');
}

/** Déplie Connecteurs et ses quatre connexions (Q2 du 05/12). */
export function deplierLesConnecteurs(): void {
  deplierLesRubriques();
  deplier('connecteurs', 'Groupe Connecteurs');
}

/** Tout ce que la barre range dans des groupes, à l'écran. */
export function deplierLaBarre(): void {
  deplierLesConnecteurs();
  deplierLesOutils();
}

/** Ouvre l'ancien « Plus d'outils » : Outils, puis « Tout le catalogue ». */
export function ouvrirLeCatalogue(): void {
  deplierLesOutils();
  fireEvent.click(screen.getByRole('button', { name: 'Tout le catalogue' }));
}

/**
 * Ce que montre la coque : la vue du volet s'il en affiche une (sous son nom
 * de la 0.89 : `email`, `calendar`, `crm`, `memory`, `files`), sinon la
 * colonne (`data-embedded-view` : une page, `chat` ou `accueil`).
 */
export function vueDeLaCoque(racine: Element | null): string | null {
  if (!racine) return null;
  const volet = racine.getAttribute('data-volet-vue');
  return volet && volet !== 'aucune' && volet !== 'board' ? volet : racine.getAttribute('data-embedded-view');
}
