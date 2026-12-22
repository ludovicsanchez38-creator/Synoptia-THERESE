/**
 * 0.93 (Plateau, passe 8) : la liste nommait la personne, jamais le restaurant facturé.
 */
import { render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import { useInvoiceStore } from '../../stores/invoiceStore';

const mockListInvoices = vi.fn();

vi.mock('../../services/api', async () => ({
  ...(await vi.importActual<typeof import('../../services/api')>('../../services/api')),
  listInvoices: (...args: unknown[]) => mockListInvoices(...args),
}));

import { InvoicesPanel } from './InvoicesPanel';

const piece = (id: string, nom: string, entreprise: string | null) => ({
  id, invoice_number: `DEV-2026-00${id}`, contact_id: `c${id}`, contact_name: nom, contact_company: entreprise, currency: 'EUR', document_type: 'devis' as const,
  issue_date: '2026-03-14T00:00:00Z', due_date: '2026-03-31T00:00:00Z', status: 'draft' as const, subtotal_ht: 100, total_tax: 20, total_ttc: 120, notes: null,
  payment_date: null, created_at: '2026-03-14T00:00:00Z', updated_at: '2026-03-14T00:00:00Z', lines: [],
});

beforeEach(() => {
  mockListInvoices.mockReset();
  useInvoiceStore.setState(useInvoiceStore.getInitialState?.() ?? {}, false);
});

it("dit l'entreprise facturée sous le nom, une seule fois par pièce", async () => {
  mockListInvoices.mockResolvedValue([piece('1', 'Sylvie Lorin', 'La Table du Port'), piece('2', 'Paul Bertin', null)]);
  render(<InvoicesPanel standalone />);
  expect(await screen.findByText('Sylvie Lorin')).toBeInTheDocument();
  expect(screen.getAllByText('La Table du Port')).toHaveLength(1);
  expect(screen.getByText('Paul Bertin').closest('td')?.querySelector('p')).toBeNull();
});
