/**
 * 0.94 (relecture du 28/12, trois cents clients et deux ans de factures dans un vrai navigateur) : chaque écran ne lisait que la
 * première page. Une relance posée sur une fiche ancienne n'apparaissait pas, un projet s'ouvrait sur « Aucun contact »,
 * et la cent unième facture ne se voyait nulle part.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Contact, Invoice } from '../services/api';

const listContacts = vi.hoisted(() => vi.fn());
const listInvoices = vi.hoisted(() => vi.fn());
vi.mock('../services/api', async (original) => ({
  ...(await original<typeof import('../services/api')>()), listContacts, listInvoices, listProjects: vi.fn().mockResolvedValue([]),
}));
vi.mock('../services/api/memory', async (original) => ({
  ...(await original<typeof import('../services/api/memory')>()), listContacts,
}));
vi.mock('../services/api/email', async (original) => ({
  ...(await original<typeof import('../services/api/email')>()), listFollowUps: vi.fn().mockResolvedValue([]),
}));

import { FollowUpsWorkspaceCanvas } from '../components/prototype/FollowUpsWorkspaceCanvas';
import { InvoicesPanel } from '../components/invoices/InvoicesPanel';
import { ProjectModal } from '../components/memory/ProjectModal';
import { useContactsStore } from '../stores/contactsStore';
import { useInvoiceStore } from '../stores/invoiceStore';
import { replierPourRecherche } from './replierPourRecherche';
import { rangerParNom, toutLeCarnet } from './toutLeCarnet';

const fiche = (rang: number, plus: Partial<Contact> = {}) => ({
  id: `c${rang}`, first_name: `Client${rang}`, last_name: 'Essai', company: null, email: null, phone: null, notes: null, tags: null, ...plus,
}) as unknown as Contact;
const ZOE = fiche(299, { first_name: 'Zoé', last_name: 'Le Goff', next_follow_up: '2027-01-04T09:00:00' } as Partial<Contact>);
const CARNET = [...Array.from({ length: 299 }, (_, i) => fiche(i)), ZOE];
const parPages = <T,>(tout: T[]) => async (debut = 0, nombre = 50) => tout.slice(debut, debut + nombre);

beforeEach(() => {
  listContacts.mockReset().mockImplementation(parPages(CARNET));
  useContactsStore.setState({ contacts: [], loaded: false, truncated: false, error: null });
});

describe('le carnet se lit en entier', () => {
  it('page après page, sans doublon ni page de trop', async () => {
    const carnet = await toutLeCarnet(listContacts);
    expect(carnet.incomplet).toBe(false);
    expect(carnet.contacts).toHaveLength(300);
    expect(listContacts.mock.calls).toEqual([[0, 200], [200, 200]]);
  });

  it('une page en panne garde ce qui est lu et le dit ; la première en panne reste une panne', async () => {
    listContacts.mockImplementation(async (debut: number) => { if (debut) throw new Error('coupé'); return CARNET.slice(0, 200); });
    expect(await toutLeCarnet(listContacts)).toMatchObject({ incomplet: true, contacts: { length: 200 } });
    listContacts.mockRejectedValue(new Error('coupé'));
    await expect(toutLeCarnet(listContacts)).rejects.toThrow('coupé');
  });

  it('le magasin commun tient tout le carnet : Rechercher et le mode démo connaissent la trois centième fiche', async () => {
    await useContactsStore.getState().fetchContacts();
    expect(useContactsStore.getState().contacts.map((c) => c.id)).toContain(ZOE.id);
    expect(useContactsStore.getState().truncated).toBe(false);
  });

  it('une liste à dérouler se range par l’alphabet, accents compris', () => {
    const noms = [{ first_name: 'Zoé' }, { first_name: 'émile' }, { company: 'Domaine Roy', first_name: null, last_name: null }, { first_name: 'Eva' }];
    expect(rangerParNom(noms.map((n, i) => fiche(i, { last_name: null, ...n } as Partial<Contact>))).map((c) => c.first_name ?? c.company))
      .toEqual(['Domaine Roy', 'émile', 'Eva', 'Zoé']);
  });
});

describe('les écrans qui en dépendent', () => {
  it('une relance posée sur une fiche ancienne apparaît', async () => {
    render(<FollowUpsWorkspaceCanvas onClose={vi.fn()} onOpenEmail={vi.fn()} />);
    expect(await screen.findByText(/Zoé Le Goff/)).toBeInTheDocument();
  });

  it('un projet lié à une fiche ancienne montre son client', async () => {
    render(<ProjectModal isOpen onClose={vi.fn()} project={{ id: 'p1', name: 'Cuisine', contact_id: ZOE.id, status: 'active' } as never} />);
    await waitFor(() => expect(screen.getByRole('option', { name: /Zoé Le Goff/ })).toBeInTheDocument());
    expect((screen.getByRole('option', { name: /Zoé Le Goff/ }) as HTMLOptionElement).selected).toBe(true);
  });
});

describe('deux ans de devis et de factures', () => {
  const piece = (rang: number) => ({
    id: `f${rang}`, invoice_number: `FACT-2025-${String(rang).padStart(3, '0')}`, contact_id: 'c', contact_name: rang === 207 ? 'Marie D’Hauterive' : `Client ${rang}`,
    document_type: 'facture', currency: 'EUR', status: 'paid', issue_date: '2025-03-14', due_date: '2025-04-13', total_ttc: 100 + rang, subtotal_ht: 0, total_tax: 0, lines: [],
  }) as unknown as Invoice;
  const PIECES = Array.from({ length: 230 }, (_, i) => piece(i));

  beforeEach(() => {
    listInvoices.mockReset().mockImplementation(async ({ skip = 0, limit = 50 }: { skip?: number; limit?: number }) => PIECES.slice(skip, skip + limit));
    useInvoiceStore.setState({ invoices: [], filters: { status: 'all' }, listeTronquee: false });
  });

  it('la suite s’affiche page après page', async () => {
    render(<InvoicesPanel standalone />);
    fireEvent.click(await screen.findByRole('button', { name: 'Afficher les pièces plus anciennes' }));
    await screen.findByText('200+ pièces');
    fireEvent.click(await screen.findByRole('button', { name: 'Afficher les pièces plus anciennes' }));
    await screen.findByText('230 pièces');
    expect(screen.queryByRole('button', { name: 'Afficher les pièces plus anciennes' })).toBeNull();
    expect(screen.queryByText(/Liste incomplète/)).toBeNull();
  }, 30000);

  it('chercher une cliente d’il y a deux ans la trouve, avec l’apostrophe du clavier', async () => {
    render(<InvoicesPanel standalone />);
    await screen.findByText('100+ pièces');
    fireEvent.change(screen.getByRole('searchbox', { name: 'Chercher un devis ou une facture' }), { target: { value: "d'hauterive" } });
    await screen.findByText('1 pièce', {}, { timeout: 10000 });
    expect(within(screen.getByTestId('invoice-item')).getByText('Marie D’Hauterive')).toBeInTheDocument();
    fireEvent.change(screen.getByRole('searchbox', { name: 'Chercher un devis ou une facture' }), { target: { value: 'introuvable' } });
    expect(await screen.findByText('Aucune pièce ne correspond à « introuvable ».')).toBeInTheDocument();
  }, 30000);
});

it('la recherche plie l’apostrophe, le trait d’union et la ligature', () => {
  expect(replierPourRecherche('Marie D’Hauterive')).toBe(replierPourRecherche("marie d'hauterive"));
  expect(replierPourRecherche('Jean-Paul Cœur')).toBe('jean paul coeur');
});
