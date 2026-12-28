/** j-factures-006. L'accord porte sur un numéro entier et sur son année. */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { Invoice } from '../../services/api';
import { useBillingProfileStore } from '../../stores/billingProfileStore';
import { useInvoiceStore } from '../../stores/invoiceStore';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';
import { InvoiceForm } from './InvoiceForm';
import { InvoicesPanel } from './InvoicesPanel';

const { profil, choisir, modifier, payer } = vi.hoisted(() => ({
  profil: vi.fn(), choisir: vi.fn(), modifier: vi.fn(), payer: vi.fn(),
}));
vi.mock('../../services/api', async () => ({
  ...await vi.importActual<typeof import('../../services/api')>('../../services/api'),
  listContacts: vi.fn().mockResolvedValue([{ id: 'c', first_name: 'Jean', last_name: 'Client' }]),
  listInvoices: vi.fn().mockResolvedValue([]), getBillingProfileStatus: profil,
  choisirPremierNumero: choisir, updateInvoice: modifier, markInvoicePaid: payer,
}));

const facture: Invoice = {
  id: 'f', invoice_number: 'PROV-abc', contact_id: 'c', document_type: 'facture', status: 'draft',
  tva_applicable: true, currency: 'EUR', issue_date: '2026-07-01', due_date: '2026-07-31',
  subtotal_ht: 100, total_tax: 20, total_ttc: 120, notes: null, payment_terms: null, payment_method: null,
  late_penalty_rate: null, legal_mentions: null, converted_from_id: null, validite_jours: null, payment_date: null,
  created_at: '2026-07-01', updated_at: '2026-07-01', client_address: 'Lyon',
  lines: [{ id: 'l', invoice_id: 'f', description: 'Pose', quantity: 1, unit_price_ht: 100, tva_rate: 20, total_ht: 100, total_ttc: 120 }],
};
const depart = { choix_possible: true, annee: 2026, prochain: 'FACT-2026-001', premiere_emission: true };
const regle = { ...depart, choix_possible: false, prochain: 'FACT-2026-042' };
const profilAvec = (numerotation: typeof depart) => ({ is_complete: true, missing: [], numerotation });

beforeEach(() => {
  vi.clearAllMocks();
  useInvoiceStore.setState({ invoices: [], filters: { status: 'all' }, listeTronquee: false });
  useBillingProfileStore.setState({ missing: null });
  profil.mockResolvedValue(profilAvec(depart));
  choisir.mockResolvedValue(regle);
  modifier.mockResolvedValue(facture);
  payer.mockResolvedValue({ ...facture, status: 'paid', invoice_number: regle.prochain });
});

function ouvrir() {
  render(<PrototypeExternalActionConfirmationProvider><InvoicesPanel standalone /></PrototypeExternalActionConfirmationProvider>);
}

it('affiche le premier numéro entier, annule puis confirme une seule fois', async () => {
  ouvrir();
  fireEvent.click(await screen.findByText('Premier numéro de facture'));
  const champ = screen.getByLabelText('Numéro de départ');
  for (const valeur of ['0', '1.23', '-9', '1000000000']) {
    fireEvent.change(champ, { target: { value: valeur } });
    expect(screen.getByRole('button', { name: 'Vérifier le numéro' })).toBeDisabled();
  }
  fireEvent.change(champ, { target: { value: '042' } });
  for (const accepter of [false, true]) {
    fireEvent.click(screen.getByRole('button', { name: 'Vérifier le numéro' }));
    const carte = await screen.findByTestId('external-action-confirmation');
    expect(carte).toHaveTextContent(/définitif/);
    expect(carte).toHaveTextContent('FACT-2026-042');
    expect(choisir).not.toHaveBeenCalled();
    profil.mockResolvedValue(profilAvec(regle));
    fireEvent.click(within(carte).getByRole('button', { name: accepter ? 'Confirmer ce numéro' : 'Annuler' }));
  }
  await waitFor(() => expect(choisir).toHaveBeenCalledExactlyOnceWith({ annee: 2026, rang: 42 }));
  await waitFor(() => expect(screen.queryByLabelText('Numéro de départ')).toBeNull());
  expect(screen.getByText(/FACT-2026-042/)).toBeVisible();
  expect(modifier).not.toHaveBeenCalled();
});

it('après émission aucun champ pour recommencer la série', async () => {
  profil.mockResolvedValue(profilAvec({ ...regle, premiere_emission: false }));
  ouvrir();
  await screen.findByRole('button', { name: /Créer un devis ou une facture/ });
  expect(screen.queryByText('Premier numéro de facture')).toBeNull();
  expect(screen.queryByLabelText('Numéro de départ')).toBeNull();
});

it.each(['statut', 'paiement', 'payée'])('la carte de %s transmet le numéro relu, même si le profil change', async (voie) => {
  profil.mockResolvedValue(profilAvec(regle));
  render(<PrototypeExternalActionConfirmationProvider>
    <InvoiceForm invoice={facture} onClose={vi.fn()} onSave={vi.fn()} />
  </PrototypeExternalActionConfirmationProvider>);
  await screen.findByLabelText('Statut');
  if (voie === 'paiement') {
    fireEvent.click(screen.getByRole('button', { name: /Marquer comme payée/ }));
  } else {
    fireEvent.change(screen.getByLabelText('Statut'), { target: { value: voie === 'statut' ? 'sent' : 'paid' } });
    fireEvent.click(screen.getByRole('button', { name: 'Mettre à jour' }));
  }
  const carte = await screen.findByTestId('external-action-confirmation');
  expect(carte).toHaveTextContent(regle.prochain);
  expect(carte).not.toHaveTextContent('PROV-');
  expect(modifier).not.toHaveBeenCalled();
  expect(payer).not.toHaveBeenCalled();
  profil.mockResolvedValue(profilAvec({ ...regle, prochain: 'FACT-2026-043' }));
  await act(() => useBillingProfileStore.getState().refresh());
  fireEvent.click(within(carte).getByRole('button', { name: /^Confirmer le/ }));
  if (voie === 'statut') {
    await waitFor(() => expect(modifier).toHaveBeenCalledWith('f', expect.objectContaining({ status: 'sent', numero_attendu: regle.prochain })));
  } else {
    await waitFor(() => expect(payer).toHaveBeenCalledWith('f', expect.any(String), { numero_attendu: regle.prochain }));
  }
});

it('si la lecture du numéro échoue, le brouillon reste modifiable sans émission à l’aveugle', async () => {
  useBillingProfileStore.setState({ statutLecture: 'jamais_lu', numerotation: null });
  profil.mockRejectedValue(new Error('Hors ligne'));
  render(<PrototypeExternalActionConfirmationProvider>
    <InvoiceForm invoice={facture} onClose={vi.fn()} onSave={vi.fn()} />
  </PrototypeExternalActionConfirmationProvider>);
  await screen.findByText(/Impossible de vérifier les infos/);
  fireEvent.click(screen.getByRole('button', { name: /Marquer comme payée/ }));
  expect(screen.queryByTestId('external-action-confirmation')).toBeNull();
  fireEvent.change(screen.getByLabelText('Statut'), { target: { value: 'sent' } });
  fireEvent.click(screen.getByRole('button', { name: 'Mettre à jour' }));
  expect(screen.queryByTestId('external-action-confirmation')).toBeNull();
  await waitFor(() => expect(screen.getByText(/vérifier le numéro/i)).toBeVisible());
  expect(payer).not.toHaveBeenCalled();
  expect(modifier).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText('Statut'), { target: { value: 'draft' } });
  fireEvent.click(screen.getByRole('button', { name: 'Mettre à jour' }));
  await waitFor(() => expect(modifier).toHaveBeenCalledOnce());
});

it('ne reporte pas la saisie de décembre sur le choix de janvier et date la carte', async () => {
  ouvrir();
  fireEvent.click(await screen.findByText('Premier numéro de facture'));
  fireEvent.change(screen.getByLabelText('Numéro de départ'), { target: { value: '42' } });
  profil.mockResolvedValue(profilAvec({ ...depart, annee: 2027, prochain: 'FACT-2027-001' }));
  await act(() => useBillingProfileStore.getState().refresh());
  expect(screen.getByLabelText('Numéro de départ')).toHaveValue('');
  fireEvent.change(screen.getByLabelText('Numéro de départ'), { target: { value: '17' } });
  fireEvent.click(screen.getByRole('button', { name: 'Vérifier le numéro' }));
  const carte = await screen.findByTestId('external-action-confirmation');
  expect(carte).toHaveTextContent(/définitif pour 2027/);
  expect(carte).toHaveTextContent('FACT-2027-017');
  expect(carte).toHaveTextContent('FACT-2027-018');
  expect(carte).not.toHaveTextContent('2026');
  expect(choisir).not.toHaveBeenCalled();
});
