/**
 * 0.93 (Plateau, passe 2) : à 1366 x 768, la carte d'un mail ou d'un devis montrait
 * son début, et « Envoyer » restait plus bas, sans rien pour le dire. Les boutons
 * restent collés au bas de la pile pendant qu'on lit.
 */
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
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
});
