/** j-factures-005. La carte et l’écran reprennent les montants établis, y compris les déductions. */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import { LISTES_A_RELIRE } from '../../lib/listesARelire';
import { confirmTool } from '../../services/api/chat';
import { useChatStore } from '../../stores/chatStore';
import type { Invoice } from '../../services/api';
import { useBillingProfileStore } from '../../stores/billingProfileStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';
import { ToolConfirmationCard } from '../chat/ToolConfirmationCard';
import { InvoiceForm } from './InvoiceForm';

vi.mock('../../services/api/chat', async () => ({
  ...await vi.importActual<typeof import('../../services/api/chat')>('../../services/api/chat'),
  confirmTool: vi.fn(),
}));

const { convertir, modifier } = vi.hoisted(() => ({ convertir: vi.fn(), modifier: vi.fn() }));
vi.mock('../../services/api', async () => ({
  ...await vi.importActual<typeof import('../../services/api')>('../../services/api'),
  listContacts: vi.fn().mockResolvedValue([{ id: 'c1', first_name: 'Jean', last_name: 'Client' }]),
  getBillingProfileStatus: vi.fn().mockResolvedValue({ is_complete: true, missing: [] }),
  convertDevisToInvoice: convertir, updateInvoice: modifier,
}));

const ligne = { id: 'l1', invoice_id: 'dev', description: 'Réfection', quantity: 1, unit_price_ht: 12.34,
  tva_rate: 5.5, total_ht: 12.34, total_ttc: 13.02 };
const deduction = { ...ligne, id: 'l2', description: 'Acompte FACT-2026-007 déduit sur DEV-2026-001',
  unit_price_ht: -3, total_ht: -3, total_ttc: -3.17 };
const devis: Invoice = {
  id: 'dev', invoice_number: 'DEV-2026-001', contact_id: 'c1', document_type: 'devis',
  tva_applicable: true, currency: 'EUR', status: 'accepted',
  issue_date: '2026-09-01', due_date: '2026-10-01', subtotal_ht: 12.34, total_tax: 0.68, total_ttc: 13.02,
  notes: null, payment_terms: null, payment_method: null, late_penalty_rate: null, legal_mentions: null,
  converted_from_id: null, validite_jours: 30, payment_date: null,
  created_at: '2026-09-01T08:00:00Z', updated_at: '2026-09-01T08:00:00Z',
  lines: [ligne], solde: { empreinte: 'empreinte', deductions: [deduction], subtotal_ht: 9.34, total_tax: 0.51, total_ttc: 9.85 },
};
const facture: Invoice = { ...devis, id: 'fac', invoice_number: 'PROV-abc', document_type: 'facture',
  status: 'draft', converted_from_id: 'dev', acomptes_deduits: ['ac'], solde: null, lines: [ligne, deduction],
  subtotal_ht: 9.34, total_tax: 0.51, total_ttc: 9.85 };

function ouvrir(invoice: Invoice) {
  render(<PrototypeExternalActionConfirmationProvider>
    <InvoiceForm invoice={invoice} onClose={vi.fn()} onSave={vi.fn()} />
  </PrototypeExternalActionConfirmationProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  useBillingProfileStore.setState({ missing: null });
  convertir.mockResolvedValue(facture);
  modifier.mockResolvedValue(facture);
  useToolConfirmationStore.setState({ pending: [] });
});

it('le devis montre la déduction et le solde avant la conversion', async () => {
  ouvrir(devis);
  fireEvent.click(await screen.findByRole('button', { name: 'Facturer le solde' }));
  const dialogue = screen.getByRole('dialog', { name: 'Confirmer la conversion' });
  expect(dialogue).toHaveTextContent(/FACT-2026-007.*-3,17.*9,85/);
  expect(dialogue).not.toHaveTextContent('mêmes lignes et montants');
  expect(convertir).not.toHaveBeenCalled();
  fireEvent.click(within(dialogue).getByRole('button', { name: 'Créer le brouillon' }));
  await waitFor(() => expect(convertir).toHaveBeenCalledWith('dev', expect.objectContaining({ solde_attendu: 'empreinte' })));
});

it('un refus ne propose pas de facturer le montant entier', async () => {
  ouvrir({ ...devis, solde: { erreur: 'L’acompte est encore en brouillon.' } });
  // Le dialogue est monté avant sa première image. Vérifier la visibilité
  // dans le délai de recherche du texte, y compris si l’animation démarre tard.
  await waitFor(() => expect(screen.getByText(/acompte est encore en brouillon/)).toBeVisible());
  expect(screen.queryByRole('button', { name: 'Convertir en facture' })).toBeNull();
  expect(convertir).not.toHaveBeenCalled();
});

it('une déduction reste lisible et ne repart pas comme un prix saisi à l’émission', async () => {
  ouvrir(facture);
  await waitFor(() => expect(screen.getByText(/FACT-2026-007/)).toBeVisible());
  expect(screen.queryByRole('button', { name: 'Ajouter une ligne' })).toBeNull();
  fireEvent.change(screen.getByLabelText('Statut'), { target: { value: 'sent' } });
  fireEvent.click(screen.getByRole('button', { name: 'Mettre à jour' }));
  const carte = await screen.findByTestId('external-action-confirmation');
  expect(carte).toHaveTextContent('9,85');
  expect(carte).toHaveTextContent('FACT-2026-007');
  fireEvent.click(within(carte).getByRole('button', { name: 'Confirmer le changement de statut' }));
  await waitFor(() => expect(modifier).toHaveBeenCalledWith('fac', expect.objectContaining({ status: 'sent' })));
  expect(modifier.mock.calls[0][1].lines).toBeUndefined();
});

it('le fil lit le TTC établi au lieu de recalculer la TVA sur les montants nets', () => {
  useToolConfirmationStore.setState({ pending: [{ confirmation_id: 'c1', tool_name: 'create_invoice',
    arguments: { solde_devis: devis.invoice_number, document_type: 'facture', lines: facture.lines }, conversationId: null } as never] });
  render(<ToolConfirmationCard />);
  expect(screen.getByText('Confirmer le brouillon de facture de solde')).toBeVisible();
  expect(screen.getByText(/FACT-2026-007/)).toHaveTextContent('-3,17');
  expect(screen.getByTestId('carte-total')).toHaveTextContent(/9,85.*9,34.*0,51/);
  expect(document.body).not.toHaveTextContent('solde_devis');
});

it('réactualise le devis et le solde dans la liste ouverte au seul accord du fil', async () => {
  const relire = vi.fn();
  useChatStore.setState({ currentConversationId: 'atelier' });
  vi.mocked(confirmTool).mockResolvedValue({ status: 'executed', result: 'Brouillon créé.' } as never);
  useToolConfirmationStore.getState().add({ confirmation_id: 'solde', conversationId: 'atelier', tool_name: 'create_invoice',
    arguments: { solde_devis: devis.invoice_number, document_type: 'facture', lines: facture.lines } });
  window.addEventListener(LISTES_A_RELIRE, relire);
  try {
    render(<ToolConfirmationCard />);
    expect(relire).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer' }));
    await waitFor(() => expect(relire).toHaveBeenCalledOnce());
  } finally {
    window.removeEventListener(LISTES_A_RELIRE, relire);
  }
});

it('à l’émission les deux déductions du même acompte se distinguent par leur taux', async () => {
  const bois = { ...ligne, id: 'l4', description: 'Bois', unit_price_ht: 10, total_ht: 10, total_ttc: 12, tva_rate: 20 };
  ouvrir({ ...facture, lines: [ligne, bois, deduction, { ...deduction, id: 'l3', tva_rate: 20, total_ttc: -3.60 }],
    subtotal_ht: 16.34, total_tax: 1.91, total_ttc: 18.25 });
  fireEvent.change(await screen.findByLabelText('Statut'), { target: { value: 'sent' } });
  fireEvent.click(screen.getByRole('button', { name: 'Mettre à jour' }));
  const carte = await screen.findByTestId('external-action-confirmation');
  expect(carte).toHaveTextContent(/FACT-2026-007.*TVA 5,5 %.*-3,17.*FACT-2026-007.*TVA 20 %.*-3,60/);
});
