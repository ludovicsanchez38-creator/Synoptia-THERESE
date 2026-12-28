import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { AgentMemoryPanel } from './AgentMemoryPanel';
import { MemoryReceipt } from './MemoryReceipt';
import * as api from '../../services/api/memoryCards';
import { useDemoStore } from '../../stores/demoStore';
import { useAgentMemoryStore } from '../../stores/agentMemoryStore';

vi.mock('../../services/api/memoryCards', () => ({
  getMemoryCards: vi.fn(), getMemoryCard: vi.fn(), getMemoryScopes: vi.fn(),
  patchMemoryCard: vi.fn(), deleteMemoryCard: vi.fn(), releaseMemoryCard: vi.fn(),
  notifyMemoryChange: vi.fn(), listenMemoryChanges: () => () => {},
}));
const fiche = { id: 'c', kind: 'decision', title: 'Acompte décidé', content: 'Demande 30 %.', reason: 'Réserve le créneau.',
  subject: 'acompte', version: 1, protected: true, author: 'therese', last_author: 'utilisateur',
  scope: 'global', scope_name: 'Général', state: 'active', created_at: '2026-10-21T06:00:00Z', updated_at: '2026-10-21T06:01:00Z' } as api.MemoryCard;
beforeEach(() => {
  vi.clearAllMocks();
  useDemoStore.setState({ enabled: false });
  useAgentMemoryStore.setState({ selectedId: null, sourceMessageId: null });
  vi.mocked(api.getMemoryCards).mockResolvedValue({ items: [fiche], total: 1 });
  vi.mocked(api.getMemoryCard).mockResolvedValue(fiche);
  vi.mocked(api.getMemoryScopes).mockResolvedValue([]);
  vi.mocked(api.patchMemoryCard).mockResolvedValue({ ...fiche, version: 2 });
});

it('montre les cinq branches, les quatre types et la fiche avec sa raison', async () => {
  render(<AgentMemoryPanel />);
  expect(await screen.findByText('Acompte décidé')).toBeVisible();
  for (const label of ['Profil et consignes', 'Fiches et index', 'Journal des actions confirmées et envois', 'Brouillons en cours', 'Notes de rendez-vous']) expect(screen.getByRole('button', { name: new RegExp(label) })).toBeVisible();
  for (const label of ['Préférences', 'Faits clients et dossiers', 'Décisions et raisons', 'Corrections']) expect(screen.getByRole('option', { name: label })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Acompte décidé' }));
  expect(await screen.findByText('Réserve le créneau.')).toBeVisible();
  expect(screen.getByText('Corrigée par toi')).toBeVisible();
});

it('place le focus sur le titre du détail à chaque ouverture depuis la liste', async () => {
  render(<AgentMemoryPanel />);
  const ouvrir = await screen.findByRole('button', { name: fiche.title });
  ouvrir.focus();
  // L’effet de la première lecture déplace le focus après le rendu du titre.
  await act(async () => { fireEvent.click(ouvrir); });
  const titre = await screen.findByRole('heading', { name: fiche.title });
  expect(titre).toHaveFocus();
  ouvrir.focus();
  fireEvent.click(ouvrir);
  expect(titre).toHaveFocus();
  expect(api.getMemoryCard).toHaveBeenCalledTimes(1);
});

it('ne reprend pas le focus à la recherche si la fiche arrive après le départ de la liste', async () => {
  let livrer!: (fiche: api.MemoryCard) => void;
  vi.mocked(api.getMemoryCard).mockReturnValueOnce(new Promise(resolve => { livrer = resolve; }));
  render(<AgentMemoryPanel />);
  const ouvrir = await screen.findByRole('button', { name: fiche.title });
  ouvrir.focus();
  fireEvent.click(ouvrir);
  const recherche = screen.getByLabelText('Rechercher');
  recherche.focus();
  livrer(fiche);
  expect(await screen.findByRole('heading', { name: fiche.title })).toBeVisible();
  expect(recherche).toHaveFocus();
});

it('corrige avec la version lue puis exige une confirmation pour effacer', async () => {
  render(<AgentMemoryPanel />);
  fireEvent.click(await screen.findByRole('button', { name: 'Acompte décidé' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Modifier' }));
  fireEvent.change(screen.getByLabelText('Contenu'), { target: { value: 'Demande 40 %.' } });
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Enregistrer' })); });
  await waitFor(() => expect(api.patchMemoryCard).toHaveBeenCalledWith('c', expect.objectContaining({ version: 1, content: 'Demande 40 %.' })));
  const effacer = screen.getByRole('button', { name: 'Effacer' });
  expect(effacer).toBeEnabled();
  fireEvent.click(effacer);
  expect(api.deleteMemoryCard).not.toHaveBeenCalled();
  expect(screen.getByRole('alertdialog')).toHaveTextContent('Effacer cette fiche ?');
  fireEvent.click(screen.getByRole('button', { name: 'Effacer définitivement' }));
  await waitFor(() => expect(api.deleteMemoryCard).toHaveBeenCalled());
});

it('distingue le vide de la panne et masque tout le contenu en démonstration', async () => {
  useDemoStore.setState({ enabled: true });
  render(<AgentMemoryPanel />);
  expect(await screen.findByText('Fiche de démonstration')).toBeVisible();
  expect(screen.queryByText('Acompte décidé')).not.toBeInTheDocument();
});

it('le reçu relit le titre en base et ne conserve pas le titre d’une fiche effacée', async () => {
  const vue = render(<MemoryReceipt id="c" />);
  expect(await screen.findByRole('button', { name: 'Noté : Acompte décidé' })).toBeVisible();
  vue.unmount();
  vi.mocked(api.getMemoryCard).mockRejectedValue({ status: 404 });
  render(<MemoryReceipt id="c" />);
  expect(await screen.findByText('Fiche effacée')).toBeVisible();
  expect(screen.queryByText('Acompte décidé')).not.toBeInTheDocument();
});

const horaires = { ...fiche, kind: 'preference' as const, title: 'Non-travail le lundi', content: 'Je ne travaille pas le lundi.',
  reason: '', last_author: 'therese', protected: false, provenance_documents: 'sans_document' as const };

async function ouvrirHoraires(source: api.MemoryCard = horaires) {
  vi.mocked(api.getMemoryCards).mockResolvedValue({ items: [source], total: 1 });
  vi.mocked(api.getMemoryCard).mockResolvedValue(source);
  render(<AgentMemoryPanel />);
  fireEvent.click(await screen.findByRole('button', { name: source.title }));
  fireEvent.click(await screen.findByRole('button', { name: 'Modifier' }));
  return screen.getByLabelText('Contenu');
}

it('corrige le titre de Thérèse avec le contenu, avant de sauver la fiche', async () => {
  const contenu = await ouvrirHoraires();
  const texte = 'Je ne travaille pas le mercredi.';
  fireEvent.change(contenu, { target: { value: texte } });
  expect(screen.getByLabelText('Titre')).toHaveValue(texte);
  expect(api.patchMemoryCard).not.toHaveBeenCalled();
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Enregistrer' })); });
  expect(api.patchMemoryCard).toHaveBeenCalledWith('c', { title: texte, content: texte, reason: '', version: 1 });
});

it.each([
  'Je reste fermée le vendredi.',
  'Les rendez-vous se prennent le matin uniquement.',
  'J’utilise des enveloppes en papier recyclé.',
])('la proposition se lit et le titre reste modifiable pour « %s »', async texte => {
  const contenu = await ouvrirHoraires();
  fireEvent.change(contenu, { target: { value: texte } });
  expect(screen.getByLabelText('Titre')).toHaveValue(texte);
  fireEvent.click(screen.getByRole('button', { name: 'Garder l’ancien titre' }));
  expect(screen.getByLabelText('Titre')).toHaveValue(horaires.title);
  fireEvent.change(screen.getByLabelText('Titre'), { target: { value: 'Règles de l’atelier' } });
  fireEvent.change(contenu, { target: { value: texte + ' Sauf en août.' } });
  expect(screen.getByLabelText('Titre')).toHaveValue('Règles de l’atelier');
});

it.each(['documents', 'inconnue'] as const)('le contenu seul ne change pas le titre de provenance %s', async origine => {
  const contenu = await ouvrirHoraires({ ...horaires, provenance_documents: origine });
  fireEvent.change(contenu, { target: { value: 'Ouverture sur rendez-vous.' } });
  expect(screen.getByLabelText('Titre')).toHaveValue(horaires.title);
  expect(screen.getByText(/Vérifie aussi le titre/)).toBeVisible();
  expect(api.patchMemoryCard).not.toHaveBeenCalled();
});

it('respecte le titre déjà choisi par la personne et la limite du champ', async () => {
  const contenu = await ouvrirHoraires({ ...horaires, last_author: 'utilisateur' });
  fireEvent.change(contenu, { target: { value: 'Fermeture le jeudi.' } });
  expect(screen.getByLabelText('Titre')).toHaveValue(horaires.title);
  fireEvent.click(screen.getByRole('button', { name: 'Actualiser le titre' }));
  fireEvent.change(contenu, { target: { value: 'Fermeture en janvier. '.repeat(15) } });
  const titre = (screen.getByLabelText('Titre') as HTMLInputElement).value;
  expect(titre).toMatch(/^Fermeture en janvier/);
  expect(titre.length).toBeLessThanOrEqual(120);
  fireEvent.change(contenu, { target: { value: horaires.content } });
  expect(screen.getByLabelText('Titre')).toHaveValue(horaires.title);
});
