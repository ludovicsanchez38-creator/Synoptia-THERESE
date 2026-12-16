import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { BoardRequest, PreparationDebat } from '../../services/api/board';
import { BoardWorkspaceCanvas } from './BoardConversationCard';
import { ouverture } from './exempleDebat.testUtils';
import { categoriesDebat } from './filDebat';
import type { BoardRunState } from './usePrototypeBoardData';

const api = vi.hoisted(() => ({ getFournisseursDuBoard: vi.fn(), getOllamaStatus: vi.fn() }));
vi.mock('../../services/api', async importOriginal => ({
  ...await importOriginal<typeof import('../../services/api')>(), ...api,
}));
vi.mock('../../lib/modeDuBoardParDefaut', () => ({ modeDuBoardParDefaut: async () => 'cloud' }));

const initial: BoardRunState = {
  status: 'idle', question: '', context: '', mode: 'cloud', phase: '', isSearchingWeb: false,
  advisors: {}, synthesis: null, decisionId: null, error: null,
};
const carte: PreparationDebat = { ...ouverture, empreinte: 'premier', categories: [...categoriesDebat] };
const fournisseurs = Object.fromEntries(ouverture.participants.slice(1).map(p => [p.id, p.fournisseur]));
const demande: BoardRequest = { question: ouverture.sujet, context: 'Huit places', mode: 'cloud', fournisseurs, modeles: {} };
const preparer = vi.fn();
const lancer = vi.fn();
const bouton = (name: string) => screen.getByRole('button', { name });
const debat = () => bouton('Préparer le débat');

beforeEach(() => {
  vi.clearAllMocks();
  preparer.mockResolvedValue(carte);
  lancer.mockResolvedValue(undefined);
  api.getOllamaStatus.mockResolvedValue({ available: true, models: [{ name: 'local', size: 2e9 }] });
  api.getFournisseursDuBoard.mockResolvedValue({
    disponibles: [...new Set(Object.values(fournisseurs))].map(fournisseur => ({
      fournisseur, modele: ouverture.participants.find(p => p.fournisseur === fournisseur)!.modele,
    })),
    par_defaut: fournisseurs, historiques: {}, synthese: 'mistral',
  });
});

async function saisirQuestion() {
  render(<BoardWorkspaceCanvas resource={{ status: 'ready', data: { advisors: [], decisions: [] }, error: null }}
    decisionResource={null} target="new-board" run={initial} onOpenDecision={vi.fn()} onRetry={vi.fn()}
    onRetryDecision={vi.fn()} onStart={lancer} onReset={vi.fn()} onCancel={vi.fn()} preparerDebat={preparer} />);
  await screen.findByText('Qui reçoit la question');
  fireEvent.change(screen.getByLabelText('Question stratégique'), { target: { value: '  ' + ouverture.sujet } });
  fireEvent.change(screen.getByLabelText('Contexte du Board'), { target: { value: 'Huit places ' } });
}

it('offre les deux parcours avec les mêmes choix et redemande une carte après Annuler', async () => {
  await saisirQuestion();
  expect(debat()).toHaveAccessibleDescription(/25 appels/);
  expect(bouton('Préparer la délibération')).toHaveAccessibleDescription(/Avis rapide/);
  fireEvent.click(debat());
  const accord = await screen.findByTestId('debat-confirmation');
  expect(preparer).toHaveBeenCalledWith(demande);
  expect(accord).toHaveTextContent(ouverture.sujet);
  expect(accord).toHaveTextContent('Huit places');
  expect(within(accord).getAllByRole('listitem')).toHaveLength(6);
  expect(screen.getByLabelText('Question stratégique')).toBeDisabled();
  expect(bouton('Annuler')).toHaveFocus();
  fireEvent.click(bouton('Annuler'));
  await waitFor(() => expect(debat()).toHaveFocus());
  expect(screen.getByLabelText('Question stratégique')).toHaveValue('  ' + ouverture.sujet);
  expect(lancer).not.toHaveBeenCalled();
  const deuxieme = { ...carte, empreinte: 'deuxième' };
  preparer.mockResolvedValueOnce(deuxieme);
  fireEvent.click(debat());
  await screen.findByTestId('debat-confirmation');
  expect(preparer).toHaveBeenCalledTimes(2);
  expect(lancer).not.toHaveBeenCalled();
  const confirmer = bouton('Confirmer et lancer');
  fireEvent.click(confirmer);
  fireEvent.click(confirmer);
  await waitFor(() => expect(lancer).toHaveBeenCalledOnce());
  expect(lancer).toHaveBeenCalledWith(demande, deuxieme);
  expect(window.localStorage.setItem).not.toHaveBeenCalledWith('therese-cloud-consent', expect.anything());
});

it('garde la voie souveraine séparée, avec cinq choix locaux et aucun fournisseur distant', async () => {
  await saisirQuestion();
  const souverain = screen.getByRole('radio', { name: /Souverain/ });
  await waitFor(() => expect(souverain).not.toHaveAttribute('aria-disabled'));
  fireEvent.click(souverain);
  const local = { ...carte, mode: 'sovereign', recherche_web: false, categories: [], appels_max: 11,
    participants: carte.participants.map(p => ({ ...p, fournisseur: 'ollama', modele: 'local' })) };
  preparer.mockResolvedValueOnce(local);
  expect(debat()).toHaveAccessibleDescription(/11 appels/);
  fireEvent.click(debat());
  expect(await screen.findByTestId('debat-confirmation')).toHaveTextContent('11 appels au plus');
  const requete = { question: demande.question, context: demande.context, mode: 'sovereign',
    ollama_models: Object.fromEntries(Object.keys(fournisseurs).map(id => [id, 'local'])) };
  expect(preparer).toHaveBeenCalledWith(requete);
  expect(lancer).not.toHaveBeenCalled();
  fireEvent.click(bouton('Confirmer et lancer'));
  await waitFor(() => expect(lancer).toHaveBeenCalledWith(requete, local));
  expect(window.localStorage.setItem).not.toHaveBeenCalledWith('therese-cloud-consent', expect.anything());
});

it('conserve la saisie et refuse de réutiliser une carte périmée ou une préparation en échec', async () => {
  await saisirQuestion();
  preparer.mockRejectedValueOnce(new Error('Service indisponible.'));
  fireEvent.click(debat());
  expect(await screen.findByRole('alert')).toHaveTextContent('Service indisponible.');
  expect(lancer).not.toHaveBeenCalled();
  lancer.mockRejectedValueOnce(new Error('Prépare le débat à nouveau pour confirmer ses destinataires.'));
  fireEvent.click(debat());
  await screen.findByTestId('debat-confirmation');
  fireEvent.click(bouton('Confirmer et lancer'));
  expect(await screen.findByRole('alert')).toHaveTextContent('Prépare le débat à nouveau');
  expect(screen.queryByTestId('debat-confirmation')).toBeNull();
  expect(screen.getByLabelText('Contexte du Board')).toHaveValue('Huit places ');
  await waitFor(() => expect(debat()).toHaveFocus());
  fireEvent.click(bouton('Préparer la délibération'));
  expect(await screen.findByTestId('board-confirmation')).toHaveTextContent('Avis rapide');
  fireEvent.click(bouton('Confirmer et lancer'));
  expect(lancer).toHaveBeenLastCalledWith(demande);
  expect(preparer).toHaveBeenCalledTimes(2);
});

it('permet de relire une longue carte Avis rapide au clavier et garde les boutons hors du défilement', async () => {
  await saisirQuestion();
  const champ = screen.getByLabelText('Contexte du Board');
  const contexte = 'Huit places disponibles. '.repeat(60);
  fireEvent.change(champ, { target: { value: contexte } });
  fireEvent.click(bouton('Préparer la délibération'));
  const detail = await screen.findByRole('region', { name: 'Détail de l’avis rapide' });
  expect(detail).toHaveAttribute('tabindex', '0');
  expect(detail).toHaveTextContent(ouverture.sujet);
  expect(detail).toHaveTextContent(contexte.trim());
  expect(within(detail).queryByRole('button')).toBeNull();
  expect(bouton('Annuler')).toHaveFocus();
  fireEvent.click(bouton('Annuler'));
  await waitFor(() => expect(bouton('Préparer la délibération')).toHaveFocus());
  expect(champ).toHaveValue(contexte);
  expect(lancer).not.toHaveBeenCalled();
});

it.each(['Préparer le débat', 'Préparer la délibération'])(
  '%s rend le focus à la question trop courte avec son explication sous le champ',
  async action => {
    await saisirQuestion();
    const question = screen.getByLabelText('Question stratégique');
    fireEvent.change(question, { target: { value: 'Tarif ?' } });
    fireEvent.click(bouton(action));
    await waitFor(() => expect(question).toHaveFocus());
    expect(question).toHaveValue('Tarif ?');
    expect(question).toHaveAccessibleDescription(/10 caractères/);
    expect(question).toHaveAttribute('aria-invalid', 'true');
    const alerte = screen.getByRole('alert');
    expect(alerte).toHaveTextContent('10 caractères');
    expect(question.parentElement).toContainElement(alerte);
    expect(preparer).not.toHaveBeenCalled();
    expect(lancer).not.toHaveBeenCalled();
    fireEvent.change(question, { target: { value: ouverture.sujet } });
    expect(screen.queryByRole('alert')).toBeNull();
    expect(question).not.toHaveAttribute('aria-invalid', 'true');
  },
);

it('un refus de préparation ne marque pas la question comme invalide', async () => {
  await saisirQuestion();
  preparer.mockRejectedValueOnce(new Error('Service indisponible.'));
  fireEvent.click(debat());
  expect(await screen.findByRole('alert')).toHaveTextContent('Service indisponible.');
  const question = screen.getByLabelText('Question stratégique');
  expect(question).not.toHaveAttribute('aria-invalid', 'true');
  expect(question).not.toHaveAccessibleDescription(/Service indisponible/);
  expect(lancer).not.toHaveBeenCalled();
});

it('recentre le champ trop court sans laisser la WebView le couper au retour du focus', async () => {
  await saisirQuestion();
  const question = screen.getByLabelText('Question stratégique');
  const recentrer = vi.fn();
  question.scrollIntoView = recentrer;
  fireEvent.change(question, { target: { value: 'Tarif ?' } });
  fireEvent.click(debat());
  await waitFor(() => expect(question).toHaveFocus());
  expect(recentrer).toHaveBeenCalledWith({ block: 'center' });
});
