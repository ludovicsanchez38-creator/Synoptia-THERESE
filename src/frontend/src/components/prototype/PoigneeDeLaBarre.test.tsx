/**
 * 0.91, point 17 ter (consigne de Syn du 07/12) : la barre de gauche se règle
 * aussi, par une poignée sur son bord droit, dépliée seulement ; repliée, elle
 * garde ses 56 px. Sans réglage, elle garde les 240 px de la 0.90.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { REGLAGE_DE_LA_BARRE } from '../../lib/largeurReglable';
import { PoigneeDeLaBarre } from './PoigneeDuVolet';
import { classeDeLaBarre } from './surfacesDeLaCoque';

// `BarreLaterale` importe l'Aide, qui ne se charge pas sur le banc de la boucle
// (`remark-gfm` manque au node_modules partagé) : la classe de la barre est une
// fonction pure, et la poignée est montée dans un `nav` de la même classe.
function monter(repliee = false) {
  return render(
    <div data-testid="rangee">
      <nav data-testid="barre-laterale" className={classeDeLaBarre(repliee)}>
        {!repliee && <PoigneeDeLaBarre />}
      </nav>
    </div>,
  );
}

const variable = () => document.documentElement.style.getPropertyValue(REGLAGE_DE_LA_BARRE.variable);
const stock = new Map<string, string>();
beforeEach(() => {
  stock.clear();
  vi.mocked(localStorage.getItem).mockImplementation((cle: string) => stock.get(cle) ?? null);
  vi.mocked(localStorage.setItem).mockImplementation((cle: string, valeur: string) => { stock.set(cle, String(valeur)); });
  vi.mocked(localStorage.removeItem).mockImplementation((cle: string) => { stock.delete(cle); });
  document.documentElement.style.removeProperty(REGLAGE_DE_LA_BARRE.variable);
});
afterEach(() => {
  vi.mocked(localStorage.getItem).mockReset();
  vi.mocked(localStorage.setItem).mockReset();
  vi.mocked(localStorage.removeItem).mockReset();
  document.documentElement.style.removeProperty(REGLAGE_DE_LA_BARRE.variable);
});

describe('la poignée de la barre de gauche', () => {
  it('dépliée, la barre lit la largeur choisie et retombe sur 240 px sans réglage', () => {
    const classe = classeDeLaBarre(false);
    expect(classe).toContain(`w-[var(${REGLAGE_DE_LA_BARRE.variable},15rem)]`);
    expect(classe).toContain('relative');
  });

  it('repliée, la largeur choisie ne compte pas', () => {
    const classe = classeDeLaBarre(true);
    expect(classe).toContain('w-14');
    expect(classe).not.toContain(REGLAGE_DE_LA_BARRE.variable);
  });

  it('la poignée de la barre est un séparateur nommé', () => {
    monter(false);
    expect(screen.getByRole('separator', { name: /largeur de la barre/i })).toHaveAttribute('aria-orientation', 'vertical');
  });

  it('flèche droite élargit, flèche gauche réduit, bornée et gardée', () => {
    monter(false);
    screen.getByTestId('barre-laterale').getBoundingClientRect = () => ({ width: 240 }) as DOMRect;
    screen.getByTestId('rangee').getBoundingClientRect = () => ({ width: 1280 }) as DOMRect;
    const poignee = screen.getByRole('separator', { name: /largeur de la barre/i });
    fireEvent.keyDown(poignee, { key: 'ArrowRight' });
    expect(variable()).toBe('256px');
    expect(stock.get(REGLAGE_DE_LA_BARRE.cle)).toBe('256');
    fireEvent.keyDown(poignee, { key: 'End' });
    expect(variable()).toBe(`${REGLAGE_DE_LA_BARRE.maxFixe}px`);
    fireEvent.keyDown(poignee, { key: 'Home' });
    expect(variable()).toBe(`${REGLAGE_DE_LA_BARRE.min}px`);
  });

  it('glisser vers la droite élargit', () => {
    monter(false);
    screen.getByTestId('barre-laterale').getBoundingClientRect = () => ({ width: 240 }) as DOMRect;
    screen.getByTestId('rangee').getBoundingClientRect = () => ({ width: 1280 }) as DOMRect;
    const poignee = screen.getByRole('separator', { name: /largeur de la barre/i });
    fireEvent.pointerDown(poignee, { clientX: 240, pointerId: 1, button: 0 });
    fireEvent.pointerMove(poignee, { clientX: 300, pointerId: 1 });
    fireEvent.pointerUp(poignee, { clientX: 300, pointerId: 1 });
    expect(variable()).toBe('300px');
    expect(stock.get(REGLAGE_DE_LA_BARRE.cle)).toBe('300');
  });
});

describe('pendant le glissement', () => {
  it('la transition de largeur de la barre est coupée, puis rendue au lâcher', () => {
    monter(false);
    const barre = screen.getByTestId('barre-laterale');
    barre.getBoundingClientRect = () => ({ width: 240 }) as DOMRect;
    screen.getByTestId('rangee').getBoundingClientRect = () => ({ width: 1280 }) as DOMRect;
    const poignee = screen.getByRole('separator', { name: /largeur de la barre/i });
    fireEvent.pointerDown(poignee, { clientX: 240, pointerId: 1, button: 0 });
    expect(barre.style.transition).toBe('none');
    fireEvent.pointerUp(poignee, { clientX: 260, pointerId: 1 });
    expect(barre.style.transition).toBe('');
  });
});
