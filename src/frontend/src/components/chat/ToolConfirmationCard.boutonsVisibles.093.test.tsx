/**
 * 0.93 (Plateau, passe 2) : à 1366 x 768, la carte d'un mail ou d'un devis montrait
 * son début, et « Envoyer » restait plus bas, sans rien pour le dire. Les boutons
 * restent collés au bas de la pile pendant qu'on lit, et « Lire la suite » dit que
 * le texte continue : un mail ne s'envoie pas sur sa première phrase.
 */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ToolConfirmationCard } from './ToolConfirmationCard';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';

const poser = (tool_name: string, args: Record<string, unknown>) => useToolConfirmationStore.setState({
  pending: [{ confirmation_id: 'c1', tool_name, arguments: args, conversationId: null } as never],
});

describe('les boutons d’une carte longue restent en vue', () => {
  beforeEach(() => useToolConfirmationStore.setState({ pending: [] }));

  it.each([
    ['send_email', { to: 'a@clients.test', subject: 'Buffet', body: 'Bonjour,\n\n'.repeat(20) }, 'Envoyer'],
    ['create_invoice', { document_type: 'devis', lines: [{ description: 'Buffet', quantity: 1, unit_price_ht: 45 }] }, 'Confirmer'],
  ])('%s', (outil, args, bouton) => {
    poser(outil, args);
    render(<ToolConfirmationCard />);
    const zone = screen.getByTestId('choix-de-la-carte');
    expect(zone).toContainElement(screen.getByRole('button', { name: bouton }));
    expect(zone.className).toMatch(/\bsticky\b.*\bbottom-0\b/);
    expect(zone.className).toMatch(/\bbg-surface\b/);
  });

  it('les notes d’un devis se disent imprimées', () => {
    poser('create_invoice', { document_type: 'devis', notes: 'Acompte de 30 %', client_address: '12 rue des Lavandes', lines: [] });
    render(<ToolConfirmationCard />);
    expect(screen.getByText(/Notes imprimées sur la pièce/)).toBeInTheDocument();
    expect(screen.getByText(/Adresse du client/)).toBeInTheDocument();
  });

  describe('quand le texte continue sous les boutons', () => {
    let fin = 0;
    beforeEach(() => {
      vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function haut(this: HTMLElement) {
        return { top: this.dataset.testid === 'choix-de-la-carte' ? 200 : fin, width: 1, height: 1 } as DOMRect;
      });
    });
    afterEach(() => vi.restoreAllMocks());

    const monter = () => {
      poser('send_email', { to: 'a@clients.test', subject: 'Buffet', body: 'Bonjour' });
      render(<div data-testid="pile-de-cartes"><ToolConfirmationCard /></div>);
    };

    it('« Lire la suite » apparaît, avance la pile, puis disparaît au bout', () => {
      fin = 480;
      monter();
      const pile = screen.getByTestId('pile-de-cartes');
      pile.scrollBy = vi.fn();
      fireEvent.click(screen.getByRole('button', { name: 'Lire la suite' }));
      expect(pile.scrollBy).toHaveBeenCalled();
      fin = 200;
      act(() => { fireEvent.scroll(pile); });
      expect(screen.queryByRole('button', { name: 'Lire la suite' })).toBeNull();
    });

    it('un texte court n’affiche rien de plus', () => {
      fin = 200;
      monter();
      expect(screen.queryByRole('button', { name: 'Lire la suite' })).toBeNull();
    });
  });
});
