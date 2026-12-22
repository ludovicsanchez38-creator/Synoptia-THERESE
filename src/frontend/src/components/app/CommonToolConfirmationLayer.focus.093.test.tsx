import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { CommonToolConfirmationLayer } from './CommonToolConfirmationLayer';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

/**
 * 0.93, Plateau (passe 3) : les boutons collés au bas de la carte cachaient la case
 * où arrivait la touche Tab. La pile défile assez pour la montrer au-dessus d'eux.
 */
describe('une case atteinte au clavier', () => {
  beforeEach(() => useToolConfirmationStore.setState({
    pending: [{ confirmation_id: 'c1', tool_name: 'create_contact', arguments: { first_name: 'Paul' }, conversationId: null } as never],
  }));

  it('ne reste pas sous les boutons collés', () => {
    render(<CommonToolConfirmationLayer />);
    expect(screen.getByTestId('pile-de-cartes').className).toMatch(/\bscroll-pb-14\b/);
    expect(screen.getByTestId('choix-de-la-carte').className).toMatch(/\bsticky\b/);
  });
});
