/**
 * THÉRÈSE 0.90 : gestes d'essai sur la barre de gauche.
 *
 * Le rail de la 0.89 est devenu une barre (choix q3 de Ludo) et « Plus
 * d'outils » une rubrique Outils repliée par défaut (q1, q4), au bas de
 * laquelle « Tout le catalogue » ouvre l'ancienne fenêtre des capacités.
 */
import { fireEvent, screen } from '@testing-library/react';

/** Déplie la rubrique Outils (repliée par défaut). */
export function deplierLesOutils(): void {
  const groupe = document.querySelector<HTMLButtonElement>('[data-entree="groupe:outils"]');
  if (!groupe) throw new Error('Rubrique Outils introuvable dans la barre de gauche');
  if (groupe.getAttribute('aria-expanded') !== 'true') fireEvent.click(groupe);
}

/** Ouvre l'ancien « Plus d'outils » : Outils, puis « Tout le catalogue ». */
export function ouvrirLeCatalogue(): void {
  deplierLesOutils();
  fireEvent.click(screen.getByRole('button', { name: 'Tout le catalogue' }));
}
