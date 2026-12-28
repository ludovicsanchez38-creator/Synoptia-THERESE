import { useState } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { TITRES_ETABLI } from '../../lib/etabli';
import type { Contact, Invoice } from '../../services/api';
import { InvoiceWorkspaceCanvas, InvoiceWorkspaceCard } from './InvoiceConversationCard';
import type { InvoiceWorkspaceData } from './usePrototypeInvoiceData';

const contact: Contact = {
  id: 'contact-1', first_name: 'Camille', last_name: 'Martin', company: 'Atelier Martin',
  email: 'camille@example.test', phone: null, address: null, notes: null, tags: [], stage: 'client', score: 80,
  source: 'local', last_interaction: null, created_at: '2026-07-01', updated_at: '2026-07-12',
};

const invoice: Invoice = {
  id: 'invoice-1', invoice_number: 'DEV-2026-014', contact_id: contact.id,
  document_type: 'devis', tva_applicable: true, currency: 'EUR',
  issue_date: '2026-07-13T00:00:00Z', due_date: '2026-08-12T00:00:00Z', status: 'draft',
  subtotal_ht: 100, total_tax: 20, total_ttc: 120, notes: null, payment_terms: null,
  payment_method: null, late_penalty_rate: null, legal_mentions: null, converted_from_id: null,
  validite_jours: 30, payment_date: null, created_at: '2026-07-13T08:00:00Z',
  updated_at: '2026-07-13T08:00:00Z',
  lines: [{
    id: 'line-1', invoice_id: 'invoice-1', description: 'Accompagnement réel', quantity: 1,
    unit_price_ht: 100, tva_rate: 20, total_ht: 100, total_ttc: 120,
  }],
};

function data(overrides: Partial<InvoiceWorkspaceData> = {}): InvoiceWorkspaceData {
  return {
    invoices: [invoice], contacts: [contact],
    billingProfile: { is_complete: true, missing: [] }, unavailableSources: [],
    ...overrides,
  };
}

function saisirQuantite(quantite: string) {
  const onCreateDraft = vi.fn().mockResolvedValue(invoice);
  render(
    <InvoiceWorkspaceCanvas
      resource={{ status: 'ready', data: data({ invoices: [] }), error: null }}
      invoiceResource={null} selection="new-devis"
      onRetry={vi.fn()} onRetryInvoice={vi.fn()} onCreateDraft={onCreateDraft}
      onCreateContact={vi.fn()} onOpenClassic={vi.fn()}
    />,
  );
  fireEvent.change(screen.getByLabelText('Client du devis'), { target: { value: contact.id } });
  fireEvent.change(screen.getByLabelText('Description ligne 1'), { target: { value: 'Demi-journée de formation' } });
  fireEvent.change(screen.getByLabelText('Quantité ligne 1'), { target: { value: quantite } });
  fireEvent.change(screen.getByLabelText('Prix HT ligne 1'), { target: { value: '320' } });
  fireEvent.click(screen.getByRole('button', { name: 'Enregistrer le brouillon' }));
  return onCreateDraft;
}

it.each(['0,5', '0.5'])('B-1148 : une quantité %s se confirme puis se transmet', async (quantite) => {
  const onCreateDraft = saisirQuantite(quantite);
  expect(screen.getByTestId('devis-draft-confirmation')).toHaveTextContent('192,00');
  expect(onCreateDraft).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Confirmer le brouillon' }));
  await waitFor(() => expect(onCreateDraft).toHaveBeenCalledWith(expect.objectContaining({
    lines: [{ description: 'Demi-journée de formation', quantity: 0.5, unit_price_ht: 320, tva_rate: 20 }],
  })));
  expect(await screen.findByTestId('devis-draft-saved')).toBeInTheDocument();
});

it.each([
  ['0,1', 0.1, '38,40'], ['0.25', 0.25, '96,00'], ['0,75', 0.75, '288,00'],
  ['0.01', 0.01, '3,84'], ['0,125', 0.125, '48,00'], ['0.333', 0.333, '127,87'],
  ['0,90', 0.9, '345,60'], ['0.99', 0.99, '380,16'], ['1', 1, '384,00'], ['2,5', 2.5, '960,00'],
])('Rejeu B-1148 après correction : quantité %s', async (saisie, quantite, montant) => {
  const onCreateDraft = saisirQuantite(String(saisie));
  expect(screen.getByTestId('devis-draft-confirmation')).toHaveTextContent(String(montant));
  fireEvent.click(screen.getByRole('button', { name: 'Confirmer le brouillon' }));
  await waitFor(() => expect(onCreateDraft).toHaveBeenCalledWith(expect.objectContaining({
    lines: [expect.objectContaining({ quantity: quantite })],
  })));
  expect(await screen.findByTestId('devis-draft-saved')).toBeInTheDocument();
});

it.each(['0', '-0,1', '', 'abc', 'Infinity', 'NaN'])('B-1148 : refuse la quantité invalide %s', async (quantite) => {
  const onCreateDraft = saisirQuantite(quantite);
  expect(screen.getByRole('alert')).toHaveTextContent('Chaque quantité doit être strictement positive.');
  expect(screen.queryByTestId('devis-draft-confirmation')).not.toBeInTheDocument();
  await waitFor(() => expect(screen.getByLabelText('Quantité ligne 1')).toHaveFocus());
  expect(onCreateDraft).not.toHaveBeenCalled();
});

describe('InvoiceWorkspaceCard', () => {
  it('affiche uniquement les documents et contacts réels puis ouvre le détail', () => {
    const onOpenInvoice = vi.fn();
    render(
      <InvoiceWorkspaceCard
        resource={{ status: 'ready', data: data(), error: null }}
        onRetry={vi.fn()}
        onOpenInvoice={onOpenInvoice}
        onCreateDevis={vi.fn()}
        onOpenClassic={vi.fn()}
      />,
    );

    expect(screen.getByText('DEV-2026-014')).toBeInTheDocument();
    expect(screen.getByText(/Camille Martin/)).toBeInTheDocument();
    expect(screen.queryByText(/Claire Fontaine|PROPULSER/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByText('DEV-2026-014'));
    expect(onOpenInvoice).toHaveBeenCalledWith('invoice-1');
  });

  it('au plafond de page, n’affirme pas le total des documents', () => {
    const plein = data({
      invoices: Array.from({ length: 50 }, (_, i) => ({
        ...invoice,
        id: `inv-${i}`,
        invoice_number: `DEV-${i}`,
      })),
    });
    render(
      <InvoiceWorkspaceCard
        resource={{ status: 'ready', data: plein, error: null }}
        onRetry={vi.fn()}
        onOpenInvoice={vi.fn()}
        onCreateDevis={vi.fn()}
        onOpenClassic={vi.fn()}
      />,
    );
    expect(screen.getByText(/50 documents chargés \(total non mesuré\)/)).toBeInTheDocument();
  });
});

describe('InvoiceWorkspaceCanvas', () => {
  it('affiche le détail chargé par l’API sans action externe', () => {
    render(
      <InvoiceWorkspaceCanvas
        resource={{ status: 'ready', data: data(), error: null }}
        invoiceResource={{ status: 'ready', data: invoice, error: null }}
        selection="invoice-1"
        onRetry={vi.fn()}
        onRetryInvoice={vi.fn()}
        onCreateDraft={vi.fn()}
        onCreateContact={vi.fn()}
        onOpenClassic={vi.fn()}
      />,
    );

    expect(screen.getByTestId('invoice-detail')).toHaveTextContent('Accompagnement réel');
    expect(screen.getByTestId('invoice-detail')).toHaveTextContent('Lecture seule');
    expect(screen.queryByRole('button', { name: /envoyer/i })).not.toBeInTheDocument();
  });

  it('demande confirmation et ignore un double clic avant de créer le devis brouillon', async () => {
    let resolveCreation: ((value: Invoice) => void) | undefined;
    const onCreateDraft = vi.fn().mockImplementation(() => new Promise<Invoice>((resolve) => {
      resolveCreation = resolve;
    }));
    render(
      <InvoiceWorkspaceCanvas
        resource={{ status: 'ready', data: data({ invoices: [] }), error: null }}
        invoiceResource={null}
        selection="new-devis"
        onRetry={vi.fn()}
        onRetryInvoice={vi.fn()}
        onCreateDraft={onCreateDraft}
        onCreateContact={vi.fn()}
        onOpenClassic={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText('Client du devis'), { target: { value: contact.id } });
    fireEvent.change(screen.getByLabelText('Description ligne 1'), { target: { value: 'Diagnostic IA' } });
    fireEvent.change(screen.getByLabelText('Prix HT ligne 1'), { target: { value: '490' } });
    fireEvent.change(screen.getByLabelText('Date d’émission'), { target: { value: '2026-12-06' } });
    fireEvent.change(screen.getByLabelText('Validité du devis'), { target: { value: '15' } });
    expect(screen.getByLabelText('Valable jusqu’au')).toHaveValue('2026-12-21');
    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer le brouillon' }));

    expect(screen.getByTestId('devis-draft-confirmation')).toHaveTextContent('Camille Martin');
    expect(screen.getByTestId('devis-draft-confirmation')).toHaveTextContent('588');
    expect(screen.getByTestId('devis-draft-confirmation')).toHaveTextContent('21/12/2026');
    expect(screen.getByLabelText('Client du devis')).toBeDisabled();
    expect(screen.getByLabelText('Description ligne 1')).toBeDisabled();
    expect(screen.getByLabelText('Prix HT ligne 1')).toBeDisabled();
    expect(onCreateDraft).not.toHaveBeenCalled();

    const confirm = screen.getByRole('button', { name: 'Confirmer le brouillon' });
    fireEvent.click(confirm);
    fireEvent.click(confirm);
    expect(onCreateDraft).toHaveBeenCalledTimes(1);
    expect(onCreateDraft).toHaveBeenCalledWith(expect.objectContaining({
      contact_id: contact.id,
      document_type: 'devis',
      currency: 'EUR',
      issue_date: '2026-12-06',
      due_date: '2026-12-21',
      validite_jours: 15,
      lines: [{ description: 'Diagnostic IA', quantity: 1, unit_price_ht: 490, tva_rate: 20 }],
    }));

    resolveCreation?.({ ...invoice, subtotal_ht: 490, total_tax: 98, total_ttc: 588 });
    expect(await screen.findByTestId('devis-draft-saved')).toHaveTextContent('Aucun PDF n’a été généré et aucun email n’a été envoyé');
    // La valeur doit DIFFÉRER de celle déjà affichée, sinon `change` ne change
    // rien et l'état « non enregistré » n'apparaît pas. Une date en dur
    // finissait par coïncider avec l'échéance par défaut (J+30) : le test
    // devenait rouge un jour précis, sans rapport avec un défaut du produit.
    const echeance = screen.getByLabelText('Valable jusqu’au') as HTMLInputElement;
    const autreDate = echeance.value === '2027-01-15' ? '2027-02-20' : '2027-01-15';
    fireEvent.change(echeance, { target: { value: autreDate } });
    expect(screen.queryByTestId('devis-draft-saved')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Modifications non enregistrées');
  });

  it('relie la validation au premier champ de devis fautif', async () => {
    render(
      <InvoiceWorkspaceCanvas
        resource={{ status: 'ready', data: data({ invoices: [] }), error: null }}
        invoiceResource={null}
        selection="new-devis"
        onRetry={vi.fn()}
        onRetryInvoice={vi.fn()}
        onCreateDraft={vi.fn()}
        onCreateContact={vi.fn()}
        onOpenClassic={vi.fn()}
      />,
    );
    const client = screen.getByLabelText('Client du devis');
    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer le brouillon' }));
    await waitFor(() => expect(client).toHaveFocus());
    expect(client).toHaveAttribute('aria-invalid', 'true');
    expect(client).toHaveAttribute('aria-describedby', 'devis-form-error');
  });

  it('crée le premier contact dans le canevas puis le sélectionne pour poursuivre le devis', async () => {
    const onCreateContact = vi.fn().mockResolvedValue(contact);

    function FirstDevisHarness() {
      const [workspace, setWorkspace] = useState(() => data({ invoices: [], contacts: [] }));
      return (
        <InvoiceWorkspaceCanvas
          resource={{ status: 'ready', data: workspace, error: null }}
          invoiceResource={null}
          selection="new-devis"
          onRetry={vi.fn()}
          onRetryInvoice={vi.fn()}
          onCreateDraft={vi.fn()}
          onCreateContact={async (payload) => {
            const createdContact = await onCreateContact(payload);
            setWorkspace((current) => ({ ...current, contacts: [createdContact] }));
            return createdContact;
          }}
          onOpenClassic={vi.fn()}
        />
      );
    }

    render(<FirstDevisHarness />);
    expect(screen.getByTestId('invoice-first-contact-form')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Entreprise du nouveau contact'), { target: { value: 'Atelier Martin' } });
    fireEvent.change(screen.getByLabelText('Email du nouveau contact'), { target: { value: 'camille@example.test' } });
    const createButton = screen.getByRole('button', { name: 'Créer et continuer le devis' });
    fireEvent.click(createButton);
    fireEvent.click(createButton);

    await waitFor(() => expect(onCreateContact).toHaveBeenCalledTimes(1));
    expect(onCreateContact).toHaveBeenCalledWith(expect.objectContaining({
      company: 'Atelier Martin',
      email: 'camille@example.test',
    }));
    expect(await screen.findByLabelText('Client du devis')).toHaveValue(contact.id);
  });
});

describe('Le titre annoncé par la coque est celui que la surface affiche', () => {
  /**
   * Résidu du chantier E, trouvé à la relecture de release.
   *
   * Sous le verbe « Facturer », la coque annonçait « Créer un devis » pendant
   * que la surface s'intitulait « Facturer un client ». Deux noms pour un
   * même travail, dont un qui le rétrécit à son seul brouillon de départ.
   *
   * Ce test EXÉCUTE la surface et lit son titre au lieu de relire la table :
   * comparer deux littéraux dans deux fichiers ne prouve que leur égalité,
   * pas que l'écran affiche l'un des deux.
   */
  it('la surface Facturer porte le titre de TITRES_ETABLI.invoice', () => {
    render(
      <InvoiceWorkspaceCard
        resource={{ status: 'ready', data: data(), error: null }}
        onRetry={vi.fn()}
        onOpenInvoice={vi.fn()}
        onCreateDevis={vi.fn()}
        onOpenClassic={vi.fn()}
      />,
    );
    expect(screen.getByRole('heading', { level: 2, name: TITRES_ETABLI.invoice })).toBeInTheDocument();
  });
});

it('B-1082 : les taux de TVA du détail utilisent la notation française', () => {
  const piece = { ...invoice, lines: [{ ...invoice.lines[0], tva_rate: 5.5 }] };
  render(<InvoiceWorkspaceCanvas resource={{ status: 'ready', data: data(), error: null }} invoiceResource={{ status: 'ready', data: piece, error: null }} selection="invoice-1" onRetry={vi.fn()} onRetryInvoice={vi.fn()} onCreateDraft={vi.fn()} onCreateContact={vi.fn()} onOpenClassic={vi.fn()} />);
  expect(screen.getByTestId('invoice-detail')).toHaveTextContent('TVA 5,5 %');
});
it('B-1083 : la carte accorde les statuts des factures au féminin', () => {
  render(<InvoiceWorkspaceCard resource={{ status: 'ready', data: data({ invoices: [{ ...invoice, document_type: 'facture', status: 'sent' }] }), error: null }} onRetry={vi.fn()} onOpenInvoice={vi.fn()} onCreateDevis={vi.fn()} onOpenClassic={vi.fn()} />);
  expect(screen.getByText('Envoyée')).toBeInTheDocument();
});

it.each([0, 2.1, 5.5, 10, 20, 4.5, 7.7, 8.1, 12.25, 19.6])('Rejeu B-1082 : TVA %s', (taux) => {
  const piece = { ...invoice, lines: [{ ...invoice.lines[0], tva_rate: taux }] };
  render(<InvoiceWorkspaceCanvas resource={{ status: 'ready', data: data(), error: null }} invoiceResource={{ status: 'ready', data: piece, error: null }} selection="invoice-1" onRetry={vi.fn()} onRetryInvoice={vi.fn()} onCreateDraft={vi.fn()} onCreateContact={vi.fn()} onOpenClassic={vi.fn()} />);
  expect(screen.getByTestId('invoice-detail')).toHaveTextContent(`TVA ${taux.toLocaleString('fr-FR')} %`);
});
it.each([
  ['sent', 'facture', 'Envoyée'], ['paid', 'facture', 'Payée'], ['cancelled', 'facture', 'Annulée'],
  ['sent', 'devis', 'Envoyé'], ['accepted', 'devis', 'Accepté'], ['refused', 'devis', 'Refusé'],
  ['expired', 'devis', 'Expiré'], ['sent', 'avoir', 'Envoyé'], ['paid', 'avoir', 'Remboursé'], ['draft', 'facture', 'Brouillon'],
] as const)('Rejeu B-1081/B-1083 : %s %s', async (statut, type, attendu) => {
  const { libelleStatutPiece } = await import('../invoices/statutsFacture');
  expect(libelleStatutPiece(statut, type)).toBe(attendu);
  render(<InvoiceWorkspaceCard resource={{ status: 'ready', data: data({ invoices: [{ ...invoice, document_type: type, status: statut }] }), error: null }} onRetry={vi.fn()} onOpenInvoice={vi.fn()} onCreateDevis={vi.fn()} onOpenClassic={vi.fn()} />);
  expect(screen.getByText(attendu)).toBeInTheDocument();
});

it('la liste du fil et son détail signalent une facture au paiement incertain', () => {
  const anomalie = 'Le statut et les versements ne concordent pas.';
  const piece: Invoice = { ...invoice, document_type: 'facture', status: 'paid', anomalie };
  const resource = { status: 'ready' as const, data: data({ invoices: [piece] }), error: null };
  render(<InvoiceWorkspaceCard resource={resource} onRetry={vi.fn()} onOpenInvoice={vi.fn()}
    onCreateDevis={vi.fn()} onOpenClassic={vi.fn()} />);
  render(<InvoiceWorkspaceCanvas resource={resource} invoiceResource={{ status: 'ready', data: piece, error: null }}
    selection="invoice-1" onRetry={vi.fn()} onRetryInvoice={vi.fn()} onCreateDraft={vi.fn()}
    onCreateContact={vi.fn()} onOpenClassic={vi.fn()} />);
  expect(screen.queryByText('Payée')).toBeNull();
  expect(screen.getAllByText('À vérifier')).toHaveLength(2);
  expect(screen.getByTestId('invoice-detail')).toHaveTextContent(anomalie);
});
