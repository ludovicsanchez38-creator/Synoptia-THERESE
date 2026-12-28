/** Relecture du 28/12/2026 (A3) : avant d'émettre, l'écran dit l'échéance qui sera imprimée. */
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import { InvoiceForm } from './InvoiceForm';
import { useBillingProfileStore } from '../../stores/billingProfileStore';
import { type Invoice } from '../../services/api';
import { ajouterJoursCivils, localDateKey } from '../../lib/civilDate';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';

vi.mock('../../services/api', async () => ({
  ...(await vi.importActual<typeof import('../../services/api')>('../../services/api')),
  listContacts: vi.fn().mockResolvedValue([{ id: 'contact-1', first_name: 'Zoé', last_name: 'Vidal' }]),
  listInvoices: vi.fn().mockResolvedValue([]),
  getBillingProfileStatus: vi.fn().mockResolvedValue({ is_complete: true, missing: [] }),
}));

const AUJOURDHUI = localDateKey(new Date());
const dans = (jours: number) => ajouterJoursCivils(AUJOURDHUI, jours);
const enFrancais = (date: string) => date.split('-').reverse().join('/');

function brouillon(emission: string, echeance: string, choisie: boolean | null): Invoice {
  return {
    id: 'f-1', invoice_number: 'PROV-1', contact_id: 'contact-1', document_type: 'facture', tva_applicable: true, currency: 'EUR',
    issue_date: `${emission}T00:00:00`, due_date: `${echeance}T00:00:00`, echeance_choisie: choisie, status: 'draft',
    subtotal_ht: 100, total_tax: 20, total_ttc: 120, notes: null, payment_terms: null, payment_method: null, late_penalty_rate: null,
    legal_mentions: null, converted_from_id: null, validite_jours: null, payment_date: null, client_address: '2 rue des Essais',
    created_at: `${emission}T08:00:00Z`, updated_at: `${emission}T08:00:00Z`,
    lines: [{ id: 'l-1', invoice_id: 'f-1', description: 'Pose', quantity: 1, unit_price_ht: 100, tva_rate: 20, total_ht: 100, total_ttc: 120 }],
  } as Invoice;
}

beforeEach(() => {
  useBillingProfileStore.setState({
    missing: null, statutLecture: 'lu', numerotation: { annee: 2026, prochain: 'FACT-2026-007', choix_possible: false, premiere_emission: false },
  } as never);
});

it.each([
  ['une date choisie reste', brouillon(dans(-8), dans(20), true), dans(20)],
  ['une date choisie déjà passée devient celle de l’envoi', brouillon(dans(-8), dans(-2), true), AUJOURDHUI],
  ['un délai repart du jour de l’envoi', brouillon(dans(-8), dans(22), false), dans(30)],
  ['un brouillon d’avant la 0.94 glisse comme avant', brouillon(dans(-8), dans(20), null), dans(28)],
])('%s', async (_cas, piece, attendue) => {
  render(
    <PrototypeExternalActionConfirmationProvider>
      <InvoiceForm invoice={piece} onClose={vi.fn()} onSave={vi.fn()} />
    </PrototypeExternalActionConfirmationProvider>,
  );
  fireEvent.change(await screen.findByLabelText('Statut'), { target: { value: 'sent' } });
  fireEvent.click(screen.getByRole('button', { name: 'Mettre à jour' }));
  expect(await screen.findByTestId('external-action-confirmation')).toHaveTextContent(`Échéance${enFrancais(attendue)}`);
});
