import { render, screen, waitFor, act, fireEvent } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { InvoiceForm } from './InvoiceForm';
import { useBillingProfileStore } from '../../stores/billingProfileStore';
import { useStatusStore } from '../../stores/statusStore';
import { listContacts, type Invoice } from '../../services/api';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';

const { createInvoiceMock, updateInvoiceMock, getBillingProfileStatusMock, markInvoicePaidMock, updateDevisStatusMock } = vi.hoisted(() => ({
  createInvoiceMock: vi.fn(),
  updateInvoiceMock: vi.fn(),
  getBillingProfileStatusMock: vi.fn().mockResolvedValue({ is_complete: true, missing: [] }),
  markInvoicePaidMock: vi.fn(),
  updateDevisStatusMock: vi.fn(),
}));

vi.mock('../../services/api', async () => {
  const actual = await vi.importActual<typeof import('../../services/api')>('../../services/api');

  return {
    ...actual,
    listContacts: vi.fn().mockResolvedValue([
      {
        id: 'contact-1',
        first_name: 'Jean',
        last_name: 'Dupont',
        email: 'jean@example.com',
      },
    ]),
    createInvoice: createInvoiceMock,
    updateInvoice: updateInvoiceMock,
    markInvoicePaid: markInvoicePaidMock,
    updateDevisStatus: updateDevisStatusMock,
    getBillingProfileStatus: getBillingProfileStatusMock,
  };
});

const invoice: Invoice = {
  id: 'invoice-1', invoice_number: 'FAC-2026-001', contact_id: 'contact-1',
  document_type: 'facture', tva_applicable: true, currency: 'EUR',
  issue_date: '2026-07-01T00:00:00Z', due_date: '2026-07-31T00:00:00Z', status: 'sent',
  subtotal_ht: 100, total_tax: 20, total_ttc: 120, notes: null, payment_terms: null,
  payment_method: null, late_penalty_rate: null, legal_mentions: null, converted_from_id: null,
  validite_jours: null, payment_date: null, created_at: '2026-07-01T08:00:00Z',
  updated_at: '2026-07-01T08:00:00Z',
  lines: [{
    id: 'line-1', invoice_id: 'invoice-1', description: 'Accompagnement',
    quantity: 1, unit_price_ht: 100, tva_rate: 20, total_ht: 100, total_ttc: 120,
  }],
};

describe('InvoiceForm décimaux', () => {

  it.each(['paid', 'partial'] as const)('garde le détail %s en lecture seule quand les versements divergent', async (status) => {
    const anomalie = 'Le statut et les versements ne concordent pas.';
    const doute = { ...invoice, status, anomalie, reste_du: null, montant_regle: null };
    render(<InvoiceForm invoice={doute} onClose={vi.fn()} onSave={vi.fn()} />);
    const fiche = await screen.findByRole('dialog');
    expect(fiche).toHaveTextContent(anomalie);
    expect(fiche).toHaveTextContent('À vérifier');
    expect(fiche).not.toHaveTextContent(/naît en brouillon/);
    expect(fiche).not.toHaveTextContent(/Reste dû|Enregistrer le paiement|Marquer comme payée/);
    expect(screen.queryByRole('button', { name: 'Mettre à jour' })).toBeNull();
    expect(screen.getByLabelText('Prix HT ligne 1')).toBeDisabled();
    expect(markInvoicePaidMock).not.toHaveBeenCalled();
    expect(updateInvoiceMock).not.toHaveBeenCalled();
  });

  it('conserve les deux adresses, la date de prestation et le bon de commande du brouillon', async () => {
    updateInvoiceMock.mockResolvedValue(invoice);
    render(<InvoiceForm invoice={{ ...invoice, invoice_number: 'PROV-test', status: 'draft', client_address: 'Lyon' }} onClose={vi.fn()} onSave={vi.fn()} />);
    expect(await screen.findByLabelText('Adresse du destinataire')).toHaveValue('Lyon');
    fireEvent.change(screen.getByLabelText('Adresse de facturation distincte'), { target: { value: 'Paris' } });
    fireEvent.change(screen.getByLabelText('Date de livraison ou de prestation'), { target: { value: '2026-06-25' } });
    fireEvent.change(screen.getByLabelText('Numéro du bon de commande'), { target: { value: 'BC-42' } });
    fireEvent.click(screen.getByRole('button', { name: 'Mettre à jour' }));
    await waitFor(() => expect(updateInvoiceMock).toHaveBeenCalledWith('invoice-1', expect.objectContaining({
      client_address: 'Lyon', client_billing_address: 'Paris', service_date: '2026-06-25', purchase_order: 'BC-42',
    })));
  });

  beforeEach(() => {
    vi.clearAllMocks();
    createInvoiceMock.mockResolvedValue({ id: 'inv-1' });
    getBillingProfileStatusMock.mockResolvedValue({ is_complete: true, missing: [] });
    useBillingProfileStore.setState({ missing: null });
  });

  it('accepte le point du pavé numérique dans le prix HT', async () => {
    render(<InvoiceForm invoice={null} onClose={vi.fn()} onSave={vi.fn()} />);

    const priceInput = await screen.findByLabelText('Prix HT ligne 1');
    fireEvent.change(priceInput, { target: { value: '12' } });
    fireEvent.change(priceInput, { target: { value: '12.' } });
    fireEvent.change(priceInput, { target: { value: '12.5' } });

    expect(priceInput).toHaveValue('12.5');
    expect(screen.getAllByText(/12.50 €/i)).toHaveLength(2);
  });

  it('accepte aussi la virgule dans le prix HT', async () => {
    render(<InvoiceForm invoice={null} onClose={vi.fn()} onSave={vi.fn()} />);

    const priceInput = await screen.findByLabelText('Prix HT ligne 1');
    fireEvent.change(priceInput, { target: { value: '12' } });
    fireEvent.change(priceInput, { target: { value: '12,' } });
    fireEvent.change(priceInput, { target: { value: '12,5' } });

    expect(priceInput).toHaveValue('12,5');
    expect(screen.getAllByText(/12.50 €/i)).toHaveLength(2);
  });

  it('bloque les valeurs vides ou invalides à la soumission', async () => {
    window.alert = vi.fn();
    const notifValeurInvalide = vi.fn();
    useStatusStore.setState({ addNotification: notifValeurInvalide });
    render(<InvoiceForm invoice={null} onClose={vi.fn()} onSave={vi.fn()} />);

    fireEvent.change(await screen.findByLabelText(/Client/i), { target: { value: 'contact-1' } });
    fireEvent.change(screen.getByPlaceholderText('Description'), { target: { value: 'Prestation' } });
    fireEvent.change(screen.getByLabelText('Quantité ligne 1'), { target: { value: '' } });

    fireEvent.click(screen.getByRole('button', { name: /Créer/i }));

    // Vide : depuis B-011 le bouton appartient au formulaire, donc la validation
    // NATIVE du champ `required` s'interpose avant tout code applicatif. Rien
    // ne part, et c'est le navigateur qui le dit.
    expect(createInvoiceMock).not.toHaveBeenCalled();

    // Invalide sans être vide (« . » passe `required` et le filtre de saisie) :
    // c'est là que la garde applicative reste seule compétente.
    fireEvent.change(screen.getByLabelText('Quantité ligne 1'), { target: { value: '.' } });
    fireEvent.click(screen.getByRole('button', { name: /Créer/i }));

    expect(createInvoiceMock).not.toHaveBeenCalled();
    // B-407 / B-437 : jamais de boîte native. B-1068 (cycle 12) : le message vit
    // dans le pied de la modale, une notification recouvrait « Créer ».
    expect(window.alert).not.toHaveBeenCalled();
    expect(notifValeurInvalide).not.toHaveBeenCalledWith(expect.objectContaining({ title: 'Valeur invalide' }));
    expect(screen.getByTestId('invoiceform-validation')).toHaveTextContent(/nombres valides/i);
  });
});

describe('InvoiceForm - BUG-132 validation description de ligne', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    createInvoiceMock.mockResolvedValue({ id: 'inv-1' });
    getBillingProfileStatusMock.mockResolvedValue({ is_complete: true, missing: [] });
    useBillingProfileStore.setState({ missing: null });
  });

  it('une ligne par défaut sans description est bloquée avec un message ciblé, pas « ajoute une ligne »', async () => {
    const notifSpy = vi.fn();
    useStatusStore.setState({ addNotification: notifSpy });

    render(<InvoiceForm invoice={null} onClose={vi.fn()} onSave={vi.fn()} />);

    // Contact requis (sinon on bloque avant la ligne).
    fireEvent.change(await screen.findByLabelText(/Client/i), { target: { value: 'contact-1' } });
    // Description faite d'espaces : depuis B-011 la validation native du champ
    // `required` s'interpose sur une description VIDE, et elle laisse passer les
    // blancs. Le message ciblé de BUG-132 reste donc seul compétent ici — c'est
    // exactement le cas qu'il doit couvrir.
    fireEvent.change(screen.getByPlaceholderText('Description'), { target: { value: '   ' } });
    fireEvent.click(screen.getByRole('button', { name: /Créer/i }));

    expect(createInvoiceMock).not.toHaveBeenCalled();
    // B-1039 : le message ciblé vit dans le pied de la modale, plus dans une notification.
    const pied = screen.getByTestId('invoiceform-validation');
    expect(pied).toHaveTextContent(/description/i);
    expect(pied).not.toHaveTextContent(/ajoute au moins une ligne/i);
    expect(notifSpy).not.toHaveBeenCalledWith(expect.objectContaining({ title: 'Champ requis' }));
  });

  it('accepte la soumission une fois la description renseignée', async () => {
    render(<InvoiceForm invoice={null} onClose={vi.fn()} onSave={vi.fn()} />);

    fireEvent.change(await screen.findByLabelText(/Client/i), { target: { value: 'contact-1' } });
    fireEvent.change(screen.getByPlaceholderText('Description'), { target: { value: 'Prestation conseil' } });
    fireEvent.change(screen.getByLabelText('Prix HT ligne 1'), { target: { value: '100' } });

    fireEvent.click(screen.getByRole('button', { name: /Créer/i }));

    await waitFor(() => expect(createInvoiceMock).toHaveBeenCalled());
  });
});

describe('InvoiceForm - garde-fou profil émetteur (P0-PROD-2)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    createInvoiceMock.mockResolvedValue({ id: 'inv-1' });
    useBillingProfileStore.setState({ missing: null });
  });

  it('affiche l\'avertissement quand le profil émetteur est incomplet', async () => {
    getBillingProfileStatusMock.mockResolvedValue({ is_complete: false, missing: ['SIRET', 'adresse'] });

    render(<InvoiceForm invoice={null} onClose={vi.fn()} onSave={vi.fn()} />);

    expect(await screen.findByText(/Infos de ta société incomplètes/i)).toBeInTheDocument();
  });

  it('fait disparaître l\'avertissement quand le profil est complété via les Réglages, sans remonter le formulaire', async () => {
    getBillingProfileStatusMock.mockResolvedValue({ is_complete: false, missing: ['SIRET'] });

    render(<InvoiceForm invoice={null} onClose={vi.fn()} onSave={vi.fn()} />);

    expect(await screen.findByText(/Infos de ta société incomplètes/i)).toBeInTheDocument();

    // Simule la sauvegarde du profil dans Réglages (autre modale, ce composant
    // reste monté) : SettingsModal appelle useBillingProfileStore.getState().refresh()
    // après un save réussi.
    getBillingProfileStatusMock.mockResolvedValue({ is_complete: true, missing: [] });
    await act(async () => {
      await useBillingProfileStore.getState().refresh();
    });

    await waitFor(() => {
      expect(screen.queryByText(/Infos de ta société incomplètes/i)).not.toBeInTheDocument();
    });
  });
});

describe('InvoiceForm - confirmations métier 0.40', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getBillingProfileStatusMock.mockResolvedValue({ is_complete: true, missing: [] });
    useBillingProfileStore.setState({ missing: null });
    markInvoicePaidMock.mockResolvedValue({ ...invoice, status: 'paid' });
    updateInvoiceMock.mockResolvedValue(invoice);
  });

  it.each(['EUR', 'CHF'])('associe le montant reçu à son libellé et à la devise %s', async (currency) => {
    render(<InvoiceForm invoice={{ ...invoice, currency }} onClose={vi.fn()} onSave={vi.fn()} />);
    const nom = `Montant reçu (${currency})`;
    const champ = await screen.findByRole('textbox', { name: nom });
    expect(champ.id).not.toBe('');
    expect(screen.getByText(nom)).toHaveAttribute('for', champ.id);
  });

  it('ventile le reste et la date sur une seule carte de paiement', async () => {
    const onSave = vi.fn();
    const piece = { ...invoice, status: 'partial' as const, reste_du: 90.01, montant_regle: 29.99,
      versements: [{ date: '2026-03-06', montant: 29.99 }] };
    markInvoicePaidMock.mockResolvedValue({ ...piece, reste_du: 60 });
    render(
      <PrototypeExternalActionConfirmationProvider>
        <InvoiceForm invoice={piece} onClose={vi.fn()} onSave={onSave} />
      </PrototypeExternalActionConfirmationProvider>,
    );
    expect(screen.getByText(/06.03.2026.*29,99/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Montant reçu/), { target: { value: '30,01' } });
    fireEvent.change(screen.getByLabelText('Payée le'), { target: { value: '2026-03-07' } });
    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer le paiement' }));
    const carte = screen.getByTestId('external-action-confirmation');
    for (const texte of ['FAC-2026-001', '120,00', '90,01', '30,01', '60,00', '07/03/2026', 'Partiellement payée']) {
      expect(carte).toHaveTextContent(texte);
    }
    expect(markInvoicePaidMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer le paiement' }));
    await waitFor(() => expect(markInvoicePaidMock).toHaveBeenCalledWith(
      'invoice-1', '2026-03-07', { montant: 30.01, reste_attendu: 90.01 }));
    expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ reste_du: 60 }));
    expect(updateInvoiceMock).not.toHaveBeenCalled();
  });

  it.each(['0', '-30', '12,333', '120,01', '1e2'])('refuse la saisie %s sans solder', async (montant) => {
    render(<InvoiceForm invoice={invoice} onClose={vi.fn()} onSave={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/Montant reçu/), { target: { value: montant } });
    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer le paiement' }));
    expect(screen.getByTestId('invoiceform-validation')).toHaveTextContent(/montant/i);
    expect(markInvoicePaidMock).not.toHaveBeenCalled();
  });

  it('attend la confirmation avant de marquer une facture payée', async () => {
    render(
      <PrototypeExternalActionConfirmationProvider>
        <InvoiceForm invoice={invoice} onClose={vi.fn()} onSave={vi.fn()} />
      </PrototypeExternalActionConfirmationProvider>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Marquer comme payée' }));

    const preview = screen.getByTestId('external-action-confirmation');
    expect(preview).toHaveTextContent('FAC-2026-001');
    expect(preview).toHaveTextContent('120,00');
    expect(markInvoicePaidMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Confirmer le paiement' }));

    // P-155 : la date du paiement part avec lui (aujourd'hui par défaut).
    await waitFor(() => expect(markInvoicePaidMock).toHaveBeenCalledWith('invoice-1', expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/)));
  });

  it.each([
    ['Accepter', 'Confirmer l’acceptation', 'accepted'],
    ['Refuser', 'Confirmer le refus', 'refused'],
  ] as const)('attend la confirmation avant l’action devis « %s »', async (buttonLabel, confirmLabel, status) => {
    const devis = { ...invoice, invoice_number: 'DEV-2026-001', document_type: 'devis' as const };
    updateDevisStatusMock.mockResolvedValue({ ...devis, status });
    render(
      <PrototypeExternalActionConfirmationProvider>
        <InvoiceForm invoice={devis} onClose={vi.fn()} onSave={vi.fn()} />
      </PrototypeExternalActionConfirmationProvider>,
    );

    fireEvent.click(screen.getByRole('button', { name: buttonLabel }));

    expect(screen.getByTestId('external-action-confirmation')).toHaveTextContent('DEV-2026-001');
    expect(updateDevisStatusMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: confirmLabel }));

    await waitFor(() => expect(updateDevisStatusMock).toHaveBeenCalledWith('invoice-1', status));
  });

  it('ne permet pas de contourner la confirmation via le sélecteur de statut', async () => {
    const devis = { ...invoice, invoice_number: 'DEV-2026-002', document_type: 'devis' as const };
    updateInvoiceMock.mockResolvedValue({ ...devis, status: 'accepted' });
    render(
      <PrototypeExternalActionConfirmationProvider>
        <InvoiceForm invoice={devis} onClose={vi.fn()} onSave={vi.fn()} />
      </PrototypeExternalActionConfirmationProvider>,
    );

    fireEvent.change(await screen.findByLabelText('Statut'), { target: { value: 'accepted' } });
    fireEvent.click(screen.getByRole('button', { name: 'Mettre à jour' }));

    expect(screen.getByTestId('external-action-confirmation')).toHaveTextContent('Nouveau statutAccepté');
    expect(updateInvoiceMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Confirmer le changement de statut' }));

    await waitFor(() => {
      expect(updateInvoiceMock).toHaveBeenCalledWith(
        'invoice-1',
        expect.objectContaining({ status: 'accepted' }),
      );
    });
  });
});

describe('InvoiceForm - lot F plafond contacts', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getBillingProfileStatusMock.mockResolvedValue({ is_complete: true, missing: [] });
    useBillingProfileStore.setState({ missing: null });
  });

  it('demande le carnet au plafond 200, pas le défaut 50 du client HTTP', async () => {
    render(<InvoiceForm invoice={null} onClose={vi.fn()} onSave={vi.fn()} />);
    await waitFor(() => {
      expect(listContacts).toHaveBeenCalledWith(0, 200);
    });
  });
});



it('B-1081 : la confirmation d’un avoir payé dit Remboursé', async () => {
  useBillingProfileStore.setState({ missing: null });
  const avoir = { ...invoice, invoice_number: 'AV-2026-008', document_type: 'avoir' } as Invoice;
  render(<PrototypeExternalActionConfirmationProvider>
    <InvoiceForm invoice={avoir} onClose={vi.fn()} onSave={vi.fn()} />
  </PrototypeExternalActionConfirmationProvider>);
  fireEvent.change(await screen.findByLabelText('Statut'), { target: { value: 'paid' } });
  fireEvent.click(screen.getByRole('button', { name: 'Mettre à jour' }));
  expect(screen.getByTestId('external-action-confirmation')).toHaveTextContent('Nouveau statutRemboursé');
});

it.each([
  [undefined, 'Envoyée'],
  [false, 'Envoyée'],
  [true, 'Envoi non confirmé'],
] as const)('B-1081 : la carte de paiement précise le statut actuel de la facture, envoi non confirmé %s', async (incertain, attendu) => {
  vi.clearAllMocks();
  useBillingProfileStore.setState({ missing: null });
  render(<PrototypeExternalActionConfirmationProvider>
    <InvoiceForm invoice={{ ...invoice, envoi_non_confirme: incertain }} onClose={vi.fn()} onSave={vi.fn()} />
  </PrototypeExternalActionConfirmationProvider>);

  fireEvent.change(await screen.findByLabelText('Statut'), { target: { value: 'paid' } });
  fireEvent.click(screen.getByRole('button', { name: 'Mettre à jour' }));

  const carte = screen.getByTestId('external-action-confirmation');
  expect(carte).toHaveTextContent(`Statut actuel${attendu}`);
  expect(carte).not.toHaveTextContent('Statut actuelsent');
  expect(carte).toHaveTextContent('Nouveau statutPayée');
  if (incertain) expect(carte).not.toHaveTextContent('Envoyée');
  expect(markInvoicePaidMock).not.toHaveBeenCalled();
  expect(updateInvoiceMock).not.toHaveBeenCalled();
});
