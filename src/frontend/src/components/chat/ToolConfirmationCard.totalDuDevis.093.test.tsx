/**
 * 0.93 (chasse) : la carte d'un devis montrait ses lignes sans le montant qu'on accepte ;
 * il fallait croire le calcul écrit au-dessus par le modèle.
 */
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { montantsDeLigne } from '../../lib/auCentime';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

const lisible = (texte: string | null) => (texte ?? '').replace(/[\u00a0\u202f]/g, ' ');

function total(args: Record<string, unknown>): string {
  useToolConfirmationStore.getState().add({ confirmation_id: 'd-1', conversationId: 'fil-test', tool_name: 'create_invoice', arguments: args });
  render(<ToolConfirmationCard />);
  return lisible(screen.getByTestId('carte-total').textContent);
}

describe('la carte d’un devis dit son total', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('additionne deux taux de TVA', () => {
    expect(total({ document_type: 'devis', tva_applicable: true, lines: [
      { description: 'Pose', quantity: 1, unit_price_ht: 1161, tva_rate: 5.5 }, { description: 'Câble', quantity: 1, unit_price_ht: 342, tva_rate: 20 },
    ] })).toBe('Total : 1 635,26 € TTC (1 503,00 € HT + 132,26 € de TVA)');
  });

  it('ne parle pas de TVA quand la pièce n’en porte pas', () => {
    expect(total({ document_type: 'facture', tva_applicable: false, lines: [{ description: 'Séance', quantity: 2, unit_price_ht: 60, tva_rate: 0 }] }))
      .toBe('Total : 120,00 €');
  });

  it('se tait si un prix ne se lit pas', () => {
    useToolConfirmationStore.getState().add({ confirmation_id: 'd-2', conversationId: 'fil-test', tool_name: 'create_invoice', arguments: {
      document_type: 'devis', lines: [{ description: 'Pose', quantity: 1, unit_price_ht: 'à voir', tva_rate: 20 }] } });
    render(<ToolConfirmationCard />);
    expect(screen.queryByTestId('carte-total')).toBeNull();
  });
});

describe('un prix TTC retombe sur son centime', () => {
  it.each([[1, 8.32500001, 20, 8.33, 9.99], [1, 10.625, 20, 10.63, 12.76], [3, 83.33333333, 20, 250, 300], [1, 33.33, 20, 33.33, 40], [2.5, 1.25, 0, 3.13, 3.13]])(
    '%s × %s à %s %% : %s HT, %s TTC', (quantite, prix, taux, ht, ttc) => {
      expect(montantsDeLigne(quantite, prix, taux)).toEqual({ ht, ttc });
    });
  it('sans TVA, le TTC est le HT', () => {
    expect(montantsDeLigne(1, 100, 20, false)).toEqual({ ht: 100, ttc: 100 });
  });
});
