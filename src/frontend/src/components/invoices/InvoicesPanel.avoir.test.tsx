/** j-integration-029. La liste oriente vers la correction possible de la pièce. */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import { useInvoiceStore } from '../../stores/invoiceStore';
import { InvoicesPanel } from './InvoicesPanel';

const { lister, creer, modifier, supprimer } = vi.hoisted(() => ({
  lister: vi.fn(), creer: vi.fn(), modifier: vi.fn(), supprimer: vi.fn(),
}));

vi.mock('../../services/api', async () => ({
  ...await vi.importActual<typeof import('../../services/api')>('../../services/api'),
  listInvoices: lister, createInvoice: creer, updateInvoice: modifier, deleteInvoice: supprimer,
  listContacts: vi.fn().mockResolvedValue([{ id: 'zoe', first_name: 'Zoé', last_name: 'Martin' }]),
  getBillingProfileStatus: vi.fn().mockResolvedValue({ is_complete: true, missing: [] }),
}));

const facture = {
  id: 'origine', invoice_number: 'FACT-2026-042', contact_id: 'zoe', contact_name: 'Zoé Martin',
  document_type: 'facture', currency: 'CHF', client_address: '8 rue des Prés', client_billing_address: '2 rue du Port',
  issue_date: '2026-09-11', due_date: '2026-10-11', status: 'partial', total_ttc: 120, reste_du: 90,
  lines: [{ description: 'Réparation', quantity: 1, unit_price_ht: 100, tva_rate: 20 }],
};

beforeEach(() => {
  vi.clearAllMocks();
  useInvoiceStore.setState({ invoices: [], filters: { status: 'all' }, isInvoicePanelOpen: true });
  lister.mockResolvedValue([facture]);
});

it.each([
  { status: 'sent' }, { status: 'paid' }, { status: 'partial' }, { status: 'overdue' },
  { status: 'cancelled' }, { status: 'draft', sent_at: '2026-09-12' },
])('garde la facture émise $status et ouvre son avoir sans écriture', async (etat) => {
  lister.mockResolvedValue([{ ...facture, ...etat }]);
  render(<InvoicesPanel standalone />);
  const ligne = within(await screen.findByTestId('invoice-item'));
  expect(ligne.queryByRole('button', { name: /Supprimer/ })).toBeNull();
  expect(ligne.getByRole('button', { name: /PDF/ })).toBeEnabled();
  const bouton = ligne.getByRole('button', { name: /Préparer un avoir.*FACT-2026-042.*Zoé Martin/ });
  expect(bouton).toHaveAccessibleDescription(/numéro/);
  bouton.focus();
  fireEvent.click(bouton);
  const dialogue = within(await screen.findByRole('dialog', { name: /Nouvel avoir/ }));
  expect(dialogue.getByLabelText('Facture d’origine')).toHaveValue('origine');
  expect(dialogue.getByLabelText('Facture d’origine')).toHaveDisplayValue(/FACT-2026-042/);
  await waitFor(() => expect(dialogue.getByLabelText(/Client/)).toHaveValue('zoe'));
  expect(dialogue.getByLabelText('Devise')).toHaveValue('CHF');
  for (const champ of [/Client/, 'Devise', 'Facture d’origine']) {
    expect(dialogue.getByLabelText(champ)).toBeDisabled();
  }
  expect(dialogue.getByLabelText('Adresse du destinataire')).toHaveValue('8 rue des Prés');
  expect(dialogue.getByLabelText('Adresse de facturation distincte')).toHaveValue('2 rue du Port');
  expect(dialogue.getByLabelText('Description ligne 1')).toHaveValue('');
  expect(dialogue.getByLabelText('Prix HT ligne 1')).toHaveValue('0');
  fireEvent.click(dialogue.getByRole('button', { name: 'Annuler' }));
  await waitFor(() => expect(bouton).toHaveFocus());
  expect(creer).not.toHaveBeenCalled();
  expect(modifier).not.toHaveBeenCalled();
  expect(supprimer).not.toHaveBeenCalled();
});

it('ne prépare que le brouillon saisi et le rend visible après le filtre Factures', async () => {
  useInvoiceStore.setState({ filters: { document_type: 'facture', status: 'partial' } });
  const avoir = { ...facture, id: 'avoir', invoice_number: 'PROV-avoir', document_type: 'avoir',
    converted_from_id: 'origine', status: 'draft', total_ttc: 24 };
  creer.mockImplementation(async () => { lister.mockResolvedValue([avoir]); return avoir; });
  render(<InvoicesPanel standalone />);
  fireEvent.click(await screen.findByRole('button', { name: /Préparer un avoir/ }));
  const dialogue = within(await screen.findByRole('dialog', { name: /Nouvel avoir/ }));
  await waitFor(() => expect(dialogue.getByLabelText(/Client/)).toHaveValue('zoe'));
  fireEvent.change(dialogue.getByLabelText('Description ligne 1'), { target: { value: 'Régularisation' } });
  fireEvent.change(dialogue.getByLabelText('Prix HT ligne 1'), { target: { value: '20' } });
  expect(creer).not.toHaveBeenCalled();
  fireEvent.click(dialogue.getByRole('button', { name: /Créer/ }));
  await waitFor(() => expect(creer).toHaveBeenCalledOnce());
  expect(creer).toHaveBeenCalledWith(expect.objectContaining({
    converted_from_id: 'origine', document_type: 'avoir', currency: 'CHF', contact_id: 'zoe',
    lines: [expect.objectContaining({ description: 'Régularisation', quantity: 1, unit_price_ht: 20 })],
  }));
  expect(creer.mock.calls[0][0].status).toBeUndefined();
  expect(await screen.findByRole('button', { name: /^Avoir.*Brouillon.*Zoé/ })).toBeVisible();
  expect(modifier).not.toHaveBeenCalled();
  expect(supprimer).not.toHaveBeenCalled();
});

it.each([{ document_type: 'avoir' }, { anomalie: 'Règlement à vérifier' }])(
  'explique la conservation sans créer un avoir sur une pièce inadmissible', async (exception) => {
    lister.mockResolvedValue([{ ...facture, status: 'sent', ...exception }]);
    render(<InvoicesPanel standalone />);
    const ligne = await screen.findByTestId('invoice-item');
    expect(ligne).toHaveTextContent(/numéro/);
    expect(within(ligne).queryByRole('button', { name: /Supprimer|Préparer un avoir/ })).toBeNull();
    expect(supprimer).not.toHaveBeenCalled();
  },
);

it.each([
  { document_type: 'devis', status: 'sent' },
  { document_type: 'facture', status: 'draft' },
  { document_type: 'facture', status: 'cancelled' },
  { document_type: 'avoir', status: 'draft' },
])('préserve la suppression avec accord du $document_type $status', async (type) => {
  lister.mockResolvedValue([{ ...facture, ...type, invoice_number: type.document_type === 'devis' ? 'DEV-2026-012' : 'PROV-012' }]);
  render(<InvoicesPanel standalone />);
  const ligne = within(await screen.findByTestId('invoice-item'));
  expect(ligne.queryByRole('button', { name: /Préparer un avoir/ })).toBeNull();
  fireEvent.click(ligne.getByRole('button', { name: /Supprimer/ }));
  const dialogue = within(await screen.findByRole('dialog', { name: 'Confirmer la suppression' }));
  expect(supprimer).not.toHaveBeenCalled();
  fireEvent.click(dialogue.getByRole('button', { name: 'Supprimer' }));
  await waitFor(() => expect(supprimer).toHaveBeenCalledWith('origine'));
});

it('ne conserve pas la facture après annulation puis ouverture d’une pièce neuve', async () => {
  render(<InvoicesPanel standalone />);
  fireEvent.click(await screen.findByRole('button', { name: /Préparer un avoir/ }));
  fireEvent.click(await screen.findByRole('button', { name: 'Annuler' }));
  fireEvent.click(screen.getByRole('button', { name: 'Nouveau devis ou facture' }));
  const formulaire = within(await screen.findByRole('dialog', { name: 'Nouvelle facture' }));
  expect(formulaire.getByLabelText(/Client/)).toHaveValue('');
  expect(formulaire.getByLabelText(/Client/)).toBeEnabled();
  expect(formulaire.getByLabelText('Devise')).toHaveValue('EUR');
  expect(formulaire.queryByLabelText('Facture d’origine')).toBeNull();
  expect(creer).not.toHaveBeenCalled();
});
