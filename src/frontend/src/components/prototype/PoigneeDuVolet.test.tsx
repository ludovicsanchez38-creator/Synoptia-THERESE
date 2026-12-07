/**
 * 0.91, point 17 ter (retour d'un testeur relayé par Ludo, TG 24757 à 24762) :
 * le volet de droite se règle à la souris et au clavier par une poignée sur
 * son bord gauche ; la largeur choisie est gardée d'une session à l'autre ;
 * un minimum garde le volet utilisable, un maximum garde la conversation
 * lisible. Sans réglage, la largeur reste celle de la 0.90.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import {
  bornerLargeurDuVolet,
  CLE_LARGEUR_DU_VOLET,
  LARGEUR_MIN_DE_LA_CONVERSATION,
  LARGEUR_MIN_DU_VOLET,
  lireLargeurDuVolet,
  VARIABLE_LARGEUR_DU_VOLET,
} from '../../lib/largeurDuVolet';
import { PoigneeDuVolet } from './PoigneeDuVolet';
import { EnTeteDuVolet } from './VoletDeVue';
import { classeDuCadre } from './surfacesDeLaCoque';

function rect(largeur: number): DOMRect {
  return { width: largeur, height: 800, top: 0, left: 0, right: largeur, bottom: 800, x: 0, y: 0, toJSON: () => ({}) } as DOMRect;
}

/** Une rangée de 1 200 px, un volet de 520 px : jsdom ne mesure rien, on lui dit. */
function monterDansUnVolet() {
  const vue = render(
    <div data-testid="rangee">
      <aside data-testid="cadre" className={classeDuCadre(false)}>
        <PoigneeDuVolet />
      </aside>
    </div>,
  );
  screen.getByTestId('rangee').getBoundingClientRect = () => rect(1200);
  screen.getByTestId('cadre').getBoundingClientRect = () => rect(520);
  return vue;
}

const variable = () => document.documentElement.style.getPropertyValue(VARIABLE_LARGEUR_DU_VOLET);

// Le banc (`src/test/setup.ts`) remplace `localStorage` par des `vi.fn()` vides :
// un vrai stockage en mémoire, le temps de ce fichier.
const stock = new Map<string, string>();
beforeEach(() => {
  stock.clear();
  vi.mocked(localStorage.getItem).mockImplementation((cle: string) => stock.get(cle) ?? null);
  vi.mocked(localStorage.setItem).mockImplementation((cle: string, valeur: string) => { stock.set(cle, String(valeur)); });
  vi.mocked(localStorage.removeItem).mockImplementation((cle: string) => { stock.delete(cle); });
  vi.mocked(localStorage.clear).mockImplementation(() => stock.clear());
  document.documentElement.style.removeProperty(VARIABLE_LARGEUR_DU_VOLET);
});
afterEach(() => {
  vi.mocked(localStorage.getItem).mockReset();
  vi.mocked(localStorage.setItem).mockReset();
  vi.mocked(localStorage.removeItem).mockReset();
  vi.mocked(localStorage.clear).mockReset();
  document.documentElement.style.removeProperty(VARIABLE_LARGEUR_DU_VOLET);
});

describe('largeur du volet : les bornes', () => {
  it('jamais sous le minimum du volet', () => {
    expect(bornerLargeurDuVolet(100, 1200)).toBe(LARGEUR_MIN_DU_VOLET);
  });

  it('jamais au point de rendre la conversation illisible', () => {
    expect(bornerLargeurDuVolet(5000, 1200)).toBe(1200 - LARGEUR_MIN_DE_LA_CONVERSATION);
  });

  it('dans une rangée trop étroite, le minimum du volet l’emporte', () => {
    expect(bornerLargeurDuVolet(600, 700)).toBe(LARGEUR_MIN_DU_VOLET);
  });

  it('une valeur stockée illisible est ignorée', () => {
    localStorage.setItem(CLE_LARGEUR_DU_VOLET, 'n’importe quoi');
    expect(lireLargeurDuVolet()).toBeNull();
    localStorage.setItem(CLE_LARGEUR_DU_VOLET, '612');
    expect(lireLargeurDuVolet()).toBe(612);
  });
});

describe('le cadre du volet', () => {
  it('lit la largeur choisie, et retombe sur la largeur de la 0.90 sans réglage', () => {
    const cadre = classeDuCadre(false);
    expect(cadre).toContain(`w-[var(${VARIABLE_LARGEUR_DU_VOLET},min(720px,50%))]`);
    expect(cadre).toContain('min-w-[420px]');
  });

  it('agrandi ou en pleine page, la largeur choisie ne compte pas', () => {
    expect(classeDuCadre(true)).not.toContain(VARIABLE_LARGEUR_DU_VOLET);
  });
});

describe('la poignée du volet', () => {
  it('est un séparateur vertical nommé, atteignable au clavier', () => {
    monterDansUnVolet();
    const poignee = screen.getByRole('separator', { name: /largeur du volet/i });
    expect(poignee).toHaveAttribute('aria-orientation', 'vertical');
    expect(poignee).toHaveAttribute('tabindex', '0');
  });

  it('flèche gauche élargit, flèche droite réduit, et la largeur est gardée', () => {
    monterDansUnVolet();
    const poignee = screen.getByRole('separator', { name: /largeur du volet/i });
    fireEvent.keyDown(poignee, { key: 'ArrowLeft' });
    expect(variable()).toBe('536px');
    expect(localStorage.getItem(CLE_LARGEUR_DU_VOLET)).toBe('536');
    fireEvent.keyDown(poignee, { key: 'ArrowRight', shiftKey: true });
    expect(variable()).toBe('472px');
    expect(poignee).toHaveAttribute('aria-valuenow', '472');
  });

  it('Début et Fin vont aux bornes', () => {
    monterDansUnVolet();
    const poignee = screen.getByRole('separator', { name: /largeur du volet/i });
    fireEvent.keyDown(poignee, { key: 'End' });
    expect(variable()).toBe(`${1200 - LARGEUR_MIN_DE_LA_CONVERSATION}px`);
    fireEvent.keyDown(poignee, { key: 'Home' });
    expect(variable()).toBe(`${LARGEUR_MIN_DU_VOLET}px`);
  });

  it('glisser vers la gauche élargit, et la largeur est gardée au lâcher', () => {
    monterDansUnVolet();
    const poignee = screen.getByRole('separator', { name: /largeur du volet/i });
    fireEvent.pointerDown(poignee, { clientX: 700, pointerId: 1, button: 0 });
    fireEvent.pointerMove(poignee, { clientX: 600, pointerId: 1 });
    expect(variable()).toBe('620px');
    expect(localStorage.getItem(CLE_LARGEUR_DU_VOLET)).toBeNull();
    fireEvent.pointerUp(poignee, { clientX: 600, pointerId: 1 });
    expect(localStorage.getItem(CLE_LARGEUR_DU_VOLET)).toBe('620');
  });

  it('un double clic rend la largeur de la 0.90', () => {
    localStorage.setItem(CLE_LARGEUR_DU_VOLET, '600');
    monterDansUnVolet();
    expect(variable()).toBe('600px');
    fireEvent.doubleClick(screen.getByRole('separator', { name: /largeur du volet/i }));
    expect(variable()).toBe('');
    expect(localStorage.getItem(CLE_LARGEUR_DU_VOLET)).toBeNull();
  });

  it('la largeur de la session précédente est reprise à l’ouverture', () => {
    localStorage.setItem(CLE_LARGEUR_DU_VOLET, '640');
    monterDansUnVolet();
    expect(variable()).toBe('640px');
  });
});

describe('l’en-tête du volet porte la poignée', () => {
  const monter = (agrandi: boolean, pleinePage: boolean) =>
    render(
      <aside className={classeDuCadre(agrandi || pleinePage)}>
        <EnTeteDuVolet vue="email" titreId="t" agrandi={agrandi} pleinePage={pleinePage} onBasculerAgrandi={() => {}} onFermer={() => {}} />
      </aside>,
    );

  it('à côté de la conversation, la poignée est là', () => {
    monter(false, false);
    expect(screen.getByRole('separator', { name: /largeur du volet/i })).toBeInTheDocument();
  });

  it('agrandi, pas de poignée : le volet prend toute la largeur', () => {
    monter(true, false);
    expect(screen.queryByRole('separator', { name: /largeur du volet/i })).toBeNull();
  });

  it('en pleine page (fenêtre étroite), pas de poignée', () => {
    monter(false, true);
    expect(screen.queryByRole('separator', { name: /largeur du volet/i })).toBeNull();
  });

  it('la poignée vient après Fermer dans l’ordre de tabulation', () => {
    monter(false, false);
    const fermer = screen.getByRole('button', { name: /fermer mail/i });
    const poignee = screen.getByRole('separator', { name: /largeur du volet/i });
    expect(fermer.compareDocumentPosition(poignee) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});
