/** Relecture du 28/12/2026 (A3) : avant d'émettre, l'écran dit l'échéance qui sera imprimée. */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import { InvoiceForm } from './InvoiceForm';
import { useBillingProfileStore } from '../../stores/billingProfileStore';
import { createInvoice, type Invoice } from '../../services/api';
import { ajouterJoursCivils, localDateKey } from '../../lib/civilDate';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';

vi.mock('../../services/api', async () => ({
  ...(await vi.importActual<typeof import('../../services/api')>('../../services/api')),
  listContacts: vi.fn().mockResolvedValue([{ id: 'contact-1', first_name: 'Zoé', last_name: 'Vidal' }]),
  listInvoices: vi.fn().mockResolvedValue([]),
  createInvoice: vi.fn(),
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

it('une échéance posée ici reste à l’envoi, même à trente jours tout rond', async () => {
  render(
    <PrototypeExternalActionConfirmationProvider>
      <InvoiceForm invoice={brouillon(dans(-8), dans(22), false)} onClose={vi.fn()} onSave={vi.fn()} />
    </PrototypeExternalActionConfirmationProvider>,
  );
  fireEvent.change(await screen.findByLabelText(/Date d'échéance/), { target: { value: dans(12) } });
  fireEvent.change(screen.getByLabelText(/Date d'échéance/), { target: { value: dans(22) } });
  fireEvent.change(screen.getByLabelText('Statut'), { target: { value: 'sent' } });
  fireEvent.click(screen.getByRole('button', { name: 'Mettre à jour' }));
  expect(await screen.findByTestId('external-action-confirmation')).toHaveTextContent(`Échéance${enFrancais(dans(22))}`);
});

it.each([
  ['personne n’y a touché', null, dans(30), false],
  ['la personne l’a posée', dans(20), dans(20), true],
])('une facture neuve dit si son échéance a été choisie : %s', async (_cas, saisie, due_date, echeance_choisie) => {
  vi.mocked(createInvoice).mockReset().mockResolvedValue(brouillon(AUJOURDHUI, due_date, echeance_choisie));
  render(
    <PrototypeExternalActionConfirmationProvider>
      <InvoiceForm invoice={null} onClose={vi.fn()} onSave={vi.fn()} />
    </PrototypeExternalActionConfirmationProvider>,
  );
  await screen.findByRole('option', { name: /Zoé/ });
  fireEvent.change(screen.getByLabelText('Client *'), { target: { value: 'contact-1' } });
  fireEvent.change(screen.getByLabelText(/^Description.*ligne 1/), { target: { value: 'Pose' } });
  fireEvent.change(screen.getByLabelText(/^Prix.*ligne 1/), { target: { value: '100' } });
  if (saisie) fireEvent.change(screen.getByLabelText(/Date d'échéance/), { target: { value: saisie } });
  fireEvent.click(screen.getByRole('button', { name: /^(Créer|Enregistrer)/ }));
  await waitFor(() => expect(createInvoice).toHaveBeenCalledWith(expect.objectContaining({ due_date, echeance_choisie })));
});
