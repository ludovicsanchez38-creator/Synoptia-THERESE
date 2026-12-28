import React from 'react';
import { LISTES_A_RELIRE } from '../../lib/listesARelire';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { InvoicesPanel } from './InvoicesPanel';
import { useInvoiceStore } from '../../stores/invoiceStore';
import { ouvrirPdfFacture as openLocalFile } from '../../lib/pdfLocaux';
vi.mock('../../lib/pdfLocaux', () => ({ ouvrirPdfFacture: vi.fn() }));

const mockListInvoices = vi.fn();
const mockDeleteInvoice = vi.fn();
const mockGenerateInvoicePDF = vi.fn();

vi.mock('../../services/api', async () => {
  const actual = await vi.importActual<typeof import('../../services/api')>('../../services/api');

  return {
    ...actual,
    listInvoices: (...args: unknown[]) => mockListInvoices(...args),
    deleteInvoice: (...args: unknown[]) => mockDeleteInvoice(...args),
    generateInvoicePDF: (...args: unknown[]) => mockGenerateInvoicePDF(...args),
    sendInvoiceByEmail: vi.fn(),
  };
});

vi.mock('./InvoiceForm', () => ({
  InvoiceForm: () => <div data-testid="invoice-form" />,
}));

const invoice = {
  id: 'inv-1',
  invoice_number: 'FAC-001',
  contact_id: 'contact-1',
  currency: 'EUR',
  issue_date: '2026-03-14T00:00:00Z',
  due_date: '2026-03-31T00:00:00Z',
  status: 'draft' as const,
  subtotal_ht: 100,
  total_tax: 20,
  total_ttc: 120,
  notes: null,
  payment_date: null,
  created_at: '2026-03-14T00:00:00Z',
  updated_at: '2026-03-14T00:00:00Z',
  lines: [],
};

describe('InvoicesPanel suppression', () => {
  const onSubmit = vi.fn((event: React.FormEvent) => event.preventDefault());

  beforeEach(() => {
    vi.clearAllMocks();
    onSubmit.mockClear();
    mockListInvoices.mockResolvedValue([invoice]);
    mockDeleteInvoice.mockResolvedValue({ success: true });
    mockGenerateInvoicePDF.mockResolvedValue({
      pdf_path: '/tmp/FAC-001.pdf',
      invoice_number: 'FAC-001',
    });
    vi.mocked(openLocalFile).mockResolvedValue(undefined);

    useInvoiceStore.setState({
      invoices: [],
      currentInvoiceId: null,
      filters: { status: 'all' },
      isInvoicePanelOpen: true,
      draftInvoice: null,
    });
  });


  it.each(['paid', 'partial'])('isole la facture %s au règlement incertain, de la ligne à la fiche', async (status) => {
    const anomalie = 'Le statut et les versements ne concordent pas.';
    const doute = { ...invoice, contact_name: 'Alix Martin', document_type: 'facture', status, anomalie, reste_du: null, montant_regle: null };
    mockListInvoices.mockResolvedValue([doute, { ...invoice, document_type: 'facture', contact_name: 'Alba Roux', id: 'f2', invoice_number: 'FAC-002' }]);
    render(<InvoicesPanel standalone />);
    const ligne = (await screen.findByText('FAC-001')).closest('tr')!;
    expect(within(ligne).getByText('À vérifier')).toBeVisible();
    expect(ligne).toHaveTextContent(anomalie);
    expect(ligne).not.toHaveTextContent(/Payée|Partiellement payée|Reste dû/);
    expect(screen.getByRole('button', { name: /^Facture.*FAC-002.*Alba Roux/ })).toBeVisible();
    expect(within(ligne).getByRole('button', { name: /PDF/ })).toBeDisabled();
    expect(within(ligne).queryByRole('button', { name: /Supprimer|Préparer un avoir/ })).toBeNull();
    expect(ligne).toHaveTextContent(/numéro doit être conservé/);
    expect(mockDeleteInvoice).not.toHaveBeenCalled();
    fireEvent.click(within(ligne).getByRole('button', { name: /^Facture.*FAC-001/ }));
    expect(await screen.findByTestId('invoice-form')).toBeInTheDocument();
    expect(mockGenerateInvoicePDF).not.toHaveBeenCalled();
  });

  it('garde le total et le reste d’une facture partiellement payée même sous le filtre En retard', async () => {
    const piece = { ...invoice, document_type: 'facture', status: 'partial', montant_regle: 29.99,
      reste_du: 90.01, en_retard: true, envoi_non_confirme: true };
    mockListInvoices.mockResolvedValue([piece]);
    useInvoiceStore.setState({ filters: { status: 'overdue' } });
    render(<InvoicesPanel standalone />);
    await screen.findAllByText('FAC-001');
    expect(screen.getByText(/120,00/)).toBeInTheDocument();
    expect(screen.getByText(/Reste dû.*90,01/)).toBeInTheDocument();
    expect(screen.getByText(/120,00/)).toHaveClass('tabular-nums');
    expect(screen.getByText(/Reste dû.*90,01/)).toHaveClass('tabular-nums');
    expect(screen.getAllByText('Partiellement payée').length).toBeGreaterThan(0);
    expect(screen.getByText(/dont 1 pièce échue/)).toBeInTheDocument();
    expect(screen.getByText('Envoi non confirmé')).toBeInTheDocument();
  });

  it('relit le montant du même brouillon après un changement accepté dans la conversation', async () => {
    render(<InvoicesPanel standalone />);
    await screen.findAllByText('FAC-001');
    expect(useInvoiceStore.getState().invoices[0].total_ttc).toBe(120);
    mockListInvoices.mockResolvedValue([{ ...invoice, subtotal_ht: 90, total_tax: 18, total_ttc: 108 }]);
    await act(async () => { window.dispatchEvent(new CustomEvent(LISTES_A_RELIRE)); });
    expect(useInvoiceStore.getState().invoices.map(p => [p.id, p.total_ttc])).toEqual([['inv-1', 108]]);
    expect(screen.getByText(/108,00/)).toBeInTheDocument();
  });

  it('n appelle pas l API de suppression avant la confirmation explicite', async () => {
    render(<InvoicesPanel standalone />);

    await screen.findAllByText('FAC-001');

    fireEvent.click(screen.getByTitle('Supprimer'));

    expect(await screen.findByRole('dialog', { name: 'Confirmer la suppression' })).toBeInTheDocument();
    expect(mockDeleteInvoice).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));

    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: 'Confirmer la suppression' })).not.toBeInTheDocument();
    });
    expect(mockDeleteInvoice).not.toHaveBeenCalled();
  });

  it('supprime seulement après clic sur confirmer', async () => {
    render(<InvoicesPanel standalone />);

    await screen.findAllByText('FAC-001');
    fireEvent.click(screen.getByTitle('Supprimer'));
    const dialog = await screen.findByRole('dialog', { name: 'Confirmer la suppression' });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Supprimer' }));

    await waitFor(() => {
      expect(mockDeleteInvoice).toHaveBeenCalledWith('inv-1');
    });
  });

  it('ne soumet pas un formulaire parent avant confirmation explicite', async () => {
    render(
      <form onSubmit={onSubmit}>
        <InvoicesPanel standalone />
      </form>
    );

    await screen.findAllByText('FAC-001');

    fireEvent.click(screen.getByTitle('Supprimer'));

    expect(await screen.findByRole('dialog', { name: 'Confirmer la suppression' })).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
    expect(mockDeleteInvoice).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));

    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: 'Confirmer la suppression' })).not.toBeInTheDocument();
    });
    expect(onSubmit).not.toHaveBeenCalled();
    expect(mockDeleteInvoice).not.toHaveBeenCalled();
  });

  it('génère puis ouvre réellement le PDF local', async () => {
    render(<InvoicesPanel standalone />);

    await screen.findAllByText('FAC-001');
    fireEvent.click(screen.getByTitle('Générer et ouvrir le PDF'));

    await waitFor(() => {
      expect(mockGenerateInvoicePDF).toHaveBeenCalledWith('inv-1');
      expect(openLocalFile).toHaveBeenCalledWith('inv-1');
    });
  });

  it('ne présente pas un envoi email que le backend ne sait pas encore exécuter', async () => {
    render(<InvoicesPanel standalone />);

    await screen.findAllByText('FAC-001');
    expect(screen.queryByTitle('Envoyer par email')).not.toBeInTheDocument();
  });

  it('une panne de chargement n’est pas un état vide « Aucune facture »', async () => {
    mockListInvoices.mockRejectedValue(new Error('backend down'));
    render(<InvoicesPanel standalone />);

    expect(await screen.findByRole('alert')).toHaveTextContent(/Impossible de charger les devis, factures et avoirs/i);
    expect(screen.queryByText('Aucun devis ni facture')).toBeNull();
  });

  it('audit release : filtre Avoirs → le bouton de création dit « Nouvelle facture » (un avoir se crée depuis une facture)', async () => {
    mockListInvoices.mockResolvedValue([]);
    render(<InvoicesPanel standalone />);
    await screen.findByText('Aucun devis ni facture');
    fireEvent.click(screen.getByRole('button', { name: /Avoirs/ }));
    expect(screen.getByRole('button', { name: /^Nouvelle facture$/ })).toBeInTheDocument();
  });
});

describe('InvoicesPanel - lot F plafond silencieux', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockListInvoices.mockResolvedValue([invoice]);
    useInvoiceStore.setState({
      invoices: [],
      currentInvoiceId: null,
      filters: { status: 'all' },
      isInvoicePanelOpen: true,
      draftInvoice: null,
    });
  });

  it('envoie le filtre Payée au serveur plutôt que de trier le seau des 50 plus récentes', async () => {
    render(<InvoicesPanel standalone />);
    await screen.findAllByText('FAC-001');

    fireEvent.click(screen.getByRole('button', { name: 'Payée' }));

    await waitFor(() => {
      expect(mockListInvoices).toHaveBeenCalledWith(
        expect.objectContaining({ status: 'paid' }),
      );
    });
  });

  it('dit que la liste est incomplète si le plafond est atteint', async () => {
    const page = Array.from({ length: 100 }, (_, i) => ({
      ...invoice,
      id: `inv-${i}`,
      invoice_number: `FAC-${i}`,
    }));
    mockListInvoices.mockResolvedValue(page);
    render(<InvoicesPanel standalone />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/Liste incomplète/);
  });
});
