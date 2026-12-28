/**
 * Relecture du 28/12/2026 (A1, A2) : un paiement noté par erreur se retire, avec l'avant et l'après ;
 * un avoir déjà déduit se lit à côté du reste dû.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import { InvoiceForm } from './InvoiceForm';
import { cellulesStatut, resteAMontrer } from './presentationFacture';
import { useBillingProfileStore } from '../../stores/billingProfileStore';
import { type Invoice } from '../../services/api';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';

const { retirerVersementMock, markInvoicePaidMock } = vi.hoisted(() => ({ retirerVersementMock: vi.fn(), markInvoicePaidMock: vi.fn() }));

vi.mock('../../services/api', async () => ({
  ...(await vi.importActual<typeof import('../../services/api')>('../../services/api')),
  listContacts: vi.fn().mockResolvedValue([{ id: 'contact-1', first_name: 'Zoé', last_name: 'Vidal' }]),
  listInvoices: vi.fn().mockResolvedValue([]),
  getBillingProfileStatus: vi.fn().mockResolvedValue({ is_complete: true, missing: [] }),
  retirerVersement: retirerVersementMock,
  markInvoicePaid: markInvoicePaidMock,
}));

const facture = {
  id: 'f-1', invoice_number: 'FACT-2026-001', contact_id: 'contact-1', document_type: 'facture', tva_applicable: true, currency: 'EUR',
  issue_date: '2026-12-01T00:00:00', due_date: '2026-12-31T00:00:00', status: 'partial', subtotal_ht: 1000, total_tax: 200, total_ttc: 1200,
  notes: null, payment_terms: null, payment_method: null, late_penalty_rate: null, legal_mentions: null, converted_from_id: null,
  validite_jours: null, payment_date: null, sent_at: '2026-12-01T08:00:00Z', created_at: '2026-12-01T08:00:00Z', updated_at: '2026-12-01T08:00:00Z',
  versements: [{ date: '2026-12-10', montant: 100 }, { date: '2026-12-20', montant: 500 }], montant_regle: 600, reste_du: 600, avoirs_deduits: 0,
  lines: [{ id: 'l-1', invoice_id: 'f-1', description: 'Pose', quantity: 1, unit_price_ht: 1000, tva_rate: 20, total_ht: 1000, total_ttc: 1200 }],
} as Invoice;

function rendre(piece: Invoice, onSave = vi.fn()) {
  render(
    <PrototypeExternalActionConfirmationProvider>
      <InvoiceForm invoice={piece} onClose={vi.fn()} onSave={onSave} />
    </PrototypeExternalActionConfirmationProvider>,
  );
  return onSave;
}

beforeEach(() => {
  vi.clearAllMocks();
  useBillingProfileStore.setState({ missing: null });
  markInvoicePaidMock.mockResolvedValue({ ...facture, status: 'paid', reste_du: 0 });
});

it('seul le dernier paiement se retire, après l’avant et l’après', async () => {
  retirerVersementMock.mockResolvedValue({ ...facture, versements: facture.versements?.slice(0, 1), reste_du: 1100 });
  const onSave = rendre(facture);
  const boutons = screen.getAllByRole('button', { name: /^Retirer le paiement de/ });
  expect(boutons).toHaveLength(1);
  fireEvent.click(boutons[0]);
  const question = screen.getByTestId('external-action-confirmation');
  expect(question).toHaveTextContent('500,00 € le 20/12/2026');
  expect(question).toHaveTextContent('Reste dû avant600,00 €');
  expect(question).toHaveTextContent('Reste dû après1 100,00 €');
  expect(retirerVersementMock).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Retirer le paiement' }));
  await waitFor(() => expect(retirerVersementMock).toHaveBeenCalledWith('f-1', { date: '2026-12-20', montant: 500 }));
  await waitFor(() => expect(onSave).toHaveBeenCalled());
});

it('une facture payée d’un clic montre son paiement, à retirer si c’était une erreur', () => {
  rendre({ ...facture, status: 'paid', payment_date: '2026-12-20T00:00:00', versements: [{ date: '2026-12-20', montant: 1200 }], reste_du: 0 });
  expect(screen.getByRole('button', { name: /^Retirer le paiement de/ })).toBeTruthy();
});

it('l’avoir déduit se lit, et la confirmation demande le vrai reste', async () => {
  rendre({ ...facture, status: 'sent', versements: [], montant_regle: 0, avoirs_deduits: 240, reste_du: 960 });
  expect(screen.getByText(/^Avoir déduit · 240,00\s€$/)).toBeTruthy();
  expect(screen.getByText(/^Reste dû 960,00\s€$/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Enregistrer le paiement' }));
  expect(screen.getByTestId('external-action-confirmation')).toHaveTextContent('Montant reçu960,00 €');
  fireEvent.click(screen.getByRole('button', { name: 'Confirmer le paiement' }));
  await waitFor(() => expect(markInvoicePaidMock).toHaveBeenCalledWith('f-1', expect.any(String), { montant: 960, reste_attendu: 960 }));
});

it('un avoir déjà déduit n’attend aucun remboursement', () => {
  const avoir = { ...facture, id: 'a-1', document_type: 'avoir', status: 'sent', versements: [], total_ttc: 240, avoirs_deduits: null } as Invoice;
  expect(cellulesStatut({ ...avoir, a_rembourser: 0 }).paiement.texte).toBe('Déduit de la facture');
  expect(cellulesStatut({ ...avoir, a_rembourser: 140 }).paiement.texte).toMatch(/^À rembourser 140,00\s€$/);
  expect(cellulesStatut(avoir).paiement.texte).toBe('Impayé');
  rendre({ ...avoir, a_rembourser: 0 });
  expect(screen.queryByRole('button', { name: 'Marquer comme remboursé' })).toBeNull();
});

it('annulée par un avoir : plus rien à payer, et la liste dit pourquoi', () => {
  const annulee = { ...facture, status: 'cancelled', versements: [], montant_regle: 0, avoirs_deduits: 1200, reste_du: 0 } as Invoice;
  rendre(annulee);
  expect(screen.queryByRole('button', { name: /paiement|payée/ })).toBeNull();
  expect(cellulesStatut(annulee).envoi).toMatchObject({ texte: 'Annulée', sous: 'Par un avoir' });
  expect(resteAMontrer(annulee)).toBe(false);
  expect(resteAMontrer({ ...facture, status: 'overdue', avoirs_deduits: 240 })).toBe(true);
});
