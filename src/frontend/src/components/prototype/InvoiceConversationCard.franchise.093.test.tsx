/**
 * 0.93 (chasse) : en franchise de TVA, le devis de la carte « Facturer » partait à 20 %,
 * alors que le formulaire complet et la conversation partaient déjà de 0 %.
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { Contact } from '../../services/api';
import { InvoiceWorkspaceCanvas } from './InvoiceConversationCard';
import type { InvoiceWorkspaceData } from './usePrototypeInvoiceData';

const CONTACT = {
  id: 'contact-1', first_name: 'Ada', last_name: 'Fictive', company: null, email: null, phone: null, address: null, notes: null, tags: [],
  stage: 'client', score: 60, source: 'local', last_interaction: null, created_at: '2026-07-01', updated_at: '2026-07-12',
} as Contact;

function rendre(sansTva: boolean) {
  const data: InvoiceWorkspaceData = {
    invoices: [], contacts: [CONTACT], billingProfile: { is_complete: true, missing: [], sans_tva: sansTva }, unavailableSources: [],
  };
  render(
    <InvoiceWorkspaceCanvas resource={{ status: 'ready', data, error: null }} invoiceResource={null} selection="new-devis" onRetry={vi.fn()}
      onRetryInvoice={vi.fn()} onCreateDraft={vi.fn()} onCreateContact={vi.fn()} onOpenClassic={vi.fn()} />,
  );
  fireEvent.click(screen.getByRole('button', { name: 'Ajouter' }));
  return [1, 2].map((rang) => (screen.getByLabelText(`TVA ligne ${rang}`) as HTMLSelectElement).value);
}

describe('le taux proposé suit le régime du profil', () => {
  it('part de 0 % en franchise, ligne ajoutée comprise', () => {
    expect(rendre(true)).toEqual(['0', '0']);
  });
  it('part de 20 % sinon', () => {
    expect(rendre(false)).toEqual(['20', '20']);
  });
});
