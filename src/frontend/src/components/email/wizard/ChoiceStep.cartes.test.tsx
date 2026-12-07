/**
 * Point 17 sexies du plan 0.91 (Ludo, TG 24869, 06/12) : sur l'écran « Ajouter
 * un compte » mail, la carte Microsoft n'avait pas de picto dessiné et les trois
 * cartes n'étaient pas homogènes. Causes lues dans la 0.90.1 :
 * - `PanelsTopLeft` n'a pas de picto BD, il restait au trait ;
 * - un `<button>` centre son contenu verticalement : étirées par la grille, les
 *   cartes posaient picto et titre à trois hauteurs différentes ;
 * - la carte Microsoft n'avait ni pastille ni les trois points à bouclier, et le
 *   rond du picto SMTP était gris quand les deux autres étaient teintés.
 * Attendu : trois cartes de même structure (pastille, picto BD dans un rond
 * teinté, titre, phrase, trois points), contenu aligné en haut.
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ChoiceStep } from './ChoiceStep';

const TITRES = [/Gmail OAuth/, /Microsoft 365 et Outlook\.com/, /SMTP \/ IMAP classique/];

function cartes() {
  render(<ChoiceStep onSelect={vi.fn()} mcpCredentials={null} />);
  return TITRES.map((titre) => screen.getByRole('button', { name: titre }));
}

describe('ChoiceStep - trois cartes homogènes (17 sexies)', () => {
  it('chaque carte porte un picto dessiné dans un rond teinté', () => {
    for (const carte of cartes()) {
      const rond = carte.querySelector('[data-role="visuel"]');
      expect(rond, carte.textContent ?? '').toBeTruthy();
      expect(rond!.className).toContain('bg-accent-tint');
      expect(rond!.querySelector('[data-picto]'), carte.textContent ?? '').toBeTruthy();
    }
  });

  it('chaque carte aligne son contenu en haut', () => {
    for (const carte of cartes()) {
      expect(carte.className).toMatch(/\bflex\b/);
      expect(carte.className).toMatch(/\bflex-col\b/);
      expect(carte.className).toMatch(/\bjustify-start\b/);
      expect(carte.getAttribute('type')).toBe('button');
    }
  });

  it('chaque carte a une pastille et trois points', () => {
    for (const carte of cartes()) {
      expect(carte.querySelector('[data-role="pastille"]')?.textContent, carte.textContent ?? '').toBeTruthy();
      expect(carte.querySelectorAll('[data-role="point"]')).toHaveLength(3);
    }
  });

  it('la carte Microsoft dit toujours que l’identifiant Entra est requis', () => {
    const [, microsoft] = cartes();
    expect(microsoft.textContent).toMatch(/Microsoft Entra/);
  });

  it('chaque carte garde son choix au clic', () => {
    const onSelect = vi.fn();
    render(<ChoiceStep onSelect={onSelect} mcpCredentials={null} />);
    for (const titre of TITRES) screen.getByRole('button', { name: titre }).click();
    expect(onSelect.mock.calls.map((appel) => appel[0])).toEqual(['gmail', 'microsoft', 'smtp']);
  });
});
