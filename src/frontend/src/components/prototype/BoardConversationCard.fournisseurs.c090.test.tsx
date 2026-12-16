/**
 * THÉRÈSE 0.90, lot B : le parcours « Décider » montre aussi, avant le
 * lancement, qui reçoit la question, et envoie ce choix au moteur. Même
 * choix gardé que le panneau Décision (lib/fournisseursDuBoard.ts).
 *
 * Q6 (05/12) : ce canevas est désormais le seul écran Décision. Les essais
 * du lot B qui ne visaient que l'ancien Board complet (`BoardPanel`, plus
 * monté) sont repris ici, sur l'écran que la personne voit.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiMocks = vi.hoisted(() => ({
  getFournisseursDuBoard: vi.fn(),
  getOllamaStatus: vi.fn().mockResolvedValue({ available: false, models: [] }),
}));

vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, ...apiMocks };
});
vi.mock('../../lib/modeDuBoardParDefaut', () => ({ modeDuBoardParDefaut: () => Promise.resolve('cloud') }));

import type { FournisseursDuBoard } from '../../services/api';
import { CLE_DU_CHOIX } from '../../lib/fournisseursDuBoard';
import { BoardWorkspaceCanvas } from './BoardConversationCard';
import type { BoardRunState, BoardWorkspaceData } from './usePrototypeBoardData';

const ROLES = ['analyst', 'strategist', 'devil', 'pragmatic', 'visionary'];
const HISTORIQUES = { analyst: 'anthropic', strategist: 'openai', devil: 'grok', pragmatic: 'mistral', visionary: 'gemini' };

function info(disponibles: string[], parDefaut: Partial<Record<string, string | null>>): FournisseursDuBoard {
  return {
    disponibles: disponibles.map((f) => ({ fournisseur: f, modele: `modele-${f}` })),
    par_defaut: Object.fromEntries(ROLES.map((r) => [r, parDefaut[r] ?? null])),
    historiques: HISTORIQUES,
    synthese: disponibles[0] ?? null,
  };
}
const UNE_CLE = info(['mistral'], Object.fromEntries(ROLES.map((r) => [r, 'mistral'])));
const CINQ_CLES = info(['anthropic', 'openai', 'grok', 'mistral', 'gemini'], HISTORIQUES);
const stockage = new Map<string, string>();

function selectDe(nom: string): HTMLSelectElement {
  return within(screen.getByTestId('board-fournisseurs')).getByLabelText(nom) as HTMLSelectElement;
}

function preparer() {
  fireEvent.change(screen.getByLabelText('Question stratégique'), {
    target: { value: 'Dois-je ouvrir un second atelier cette année ?' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Préparer la délibération' }));
}

const idleRun: BoardRunState = {
  status: 'idle', question: '', context: '', mode: 'cloud', phase: '', isSearchingWeb: false,
  advisors: {}, synthesis: null, decisionId: null, error: null,
};
const workspace: BoardWorkspaceData = { advisors: [], decisions: [] };

function canevas(onStart = vi.fn().mockResolvedValue(undefined)) {
  render(<BoardWorkspaceCanvas
    resource={{ status: 'ready', data: workspace, error: null }} decisionResource={null}
    run={idleRun} target="new-board" onRetry={vi.fn()} onRetryDecision={vi.fn()}
    onStart={onStart} onCancel={vi.fn()} onReset={vi.fn()} onOpenClassic={vi.fn()}
  />);
  return onStart;
}

beforeEach(() => {
  vi.clearAllMocks();
  stockage.clear();
  vi.mocked(window.localStorage.getItem).mockImplementation((k: string) => stockage.get(k) ?? null);
  vi.mocked(window.localStorage.setItem).mockImplementation((k: string, v: string) => { stockage.set(k, v); });
  apiMocks.getOllamaStatus.mockResolvedValue({ available: false, models: [] });
});

describe('Lot B : le parcours Décider choisit ses fournisseurs parmi les clés saisies', () => {
  it('une seule clé : montrée avant, rappelée à la confirmation, envoyée au lancement', async () => {
    apiMocks.getFournisseursDuBoard.mockResolvedValue({
      disponibles: [{ fournisseur: 'deepseek', modele: 'modele-deepseek' }],
      par_defaut: Object.fromEntries(ROLES.map((r) => [r, 'deepseek'])),
      historiques: {},
      synthese: 'deepseek',
    });
    const onStart = canevas();

    const choix = await screen.findByTestId('board-fournisseurs');
    await waitFor(() => expect((within(choix).getByLabelText('Le Visionnaire') as HTMLSelectElement).value).toBe('deepseek'));

    fireEvent.change(screen.getByLabelText('Question stratégique'), {
      target: { value: 'Faut-il lancer un pilote maintenant ?' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Préparer la délibération' }));
    const confirmation = await screen.findByTestId('board-confirmation');
    expect(confirmation).toHaveTextContent("L'Analyste : DeepSeek · modele-deepseek");

    fireEvent.click(within(confirmation).getByRole('button', { name: 'Confirmer et lancer' }));
    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({
      mode: 'cloud',
      fournisseurs: Object.fromEntries(ROLES.map((r) => [r, 'deepseek'])),
    }));
  });

  it('aucune clé : le refus est dit avant toute confirmation', async () => {
    apiMocks.getFournisseursDuBoard.mockResolvedValue({
      disponibles: [], par_defaut: Object.fromEntries(ROLES.map((r) => [r, null])), historiques: {}, synthese: null,
    });
    const onStart = canevas();
    await screen.findByRole('button', { name: 'Ouvrir Paramètres > Service d’IA' });
    fireEvent.change(screen.getByLabelText('Question stratégique'), {
      target: { value: 'Faut-il lancer un pilote maintenant ?' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Préparer la délibération' }));
    expect(await screen.findByText(/Aucune clé d’IA n’est saisie/, { selector: '#board-form-error' })).toBeInTheDocument();
    expect(screen.queryByTestId('board-confirmation')).toBeNull();
    expect(onStart).not.toHaveBeenCalled();
  });
});

describe('Q6 : les promesses du lot B tenues par l’écran Décision unique', () => {
  it('cinq clés : chaque conseiller garde le sien ; un choix à la main est gardé pour la fois suivante', async () => {
    apiMocks.getFournisseursDuBoard.mockResolvedValue(CINQ_CLES);
    const { unmount } = render(<BoardWorkspaceCanvas
      resource={{ status: 'ready', data: workspace, error: null }} decisionResource={null}
      run={idleRun} target="new-board" onRetry={vi.fn()} onRetryDecision={vi.fn()}
      onStart={vi.fn()} onCancel={vi.fn()} onReset={vi.fn()}
    />);
    await waitFor(() => expect(selectDe("L'Analyste").value).toBe('anthropic'));
    expect(selectDe('Le Stratège').value).toBe('openai');
    expect(selectDe("L'Avocat du Diable").value).toBe('grok');
    expect(selectDe('Le Pragmatique').value).toBe('mistral');
    expect(selectDe('Le Visionnaire').value).toBe('gemini');

    fireEvent.change(selectDe("L'Analyste"), { target: { value: 'gemini' } });
    expect(JSON.parse(stockage.get(CLE_DU_CHOIX) ?? '{}')).toEqual({ analyst: 'gemini' });
    unmount();

    const onStart = canevas();
    await waitFor(() => expect(selectDe("L'Analyste").value).toBe('gemini'));
    expect(selectDe('Le Stratège').value).toBe('openai');
    preparer();
    fireEvent.click(within(await screen.findByTestId('board-confirmation')).getByRole('button', { name: 'Confirmer et lancer' }));
    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({
      fournisseurs: expect.objectContaining({ analyst: 'gemini', strategist: 'openai' }),
    }));
  });

  it('clé retirée entre le choix et le lancement : le refus nomme la clé et le conseiller, rien ne part', async () => {
    stockage.set(CLE_DU_CHOIX, JSON.stringify({ analyst: 'openai' }));
    apiMocks.getFournisseursDuBoard.mockResolvedValueOnce(
      info(['openai', 'mistral'], { analyst: 'openai', strategist: 'openai', devil: 'mistral', pragmatic: 'mistral', visionary: 'openai' }),
    );
    const onStart = canevas();
    await waitFor(() => expect(selectDe("L'Analyste").value).toBe('openai'));

    // La clé OpenAI est retirée : la relecture d'avant confirmation le voit.
    apiMocks.getFournisseursDuBoard.mockResolvedValue(UNE_CLE);
    preparer();
    const alerte = await screen.findByText(/La clé OpenAI \(L'Analyste\) n’est plus saisie/, { selector: '#board-form-error' });
    expect(alerte).toHaveAttribute('role', 'alert');
    expect(screen.queryByTestId('board-confirmation')).toBeNull();
    expect(onStart).not.toHaveBeenCalled();
    // Le choix gardé n'est pas remplacé en silence : il reste, signalé.
    await waitFor(() => expect(selectDe("L'Analyste")).toHaveAttribute('aria-invalid', 'true'));
    expect(selectDe("L'Analyste").value).toBe('openai');

    // Un autre choix lève le refus.
    fireEvent.change(selectDe("L'Analyste"), { target: { value: 'mistral' } });
    fireEvent.click(screen.getByRole('button', { name: 'Préparer la délibération' }));
    expect(await screen.findByTestId('board-confirmation')).toBeInTheDocument();
  });

  it('les clés illisibles : l’écran le dit, le lancement reste possible et le moteur tranche', async () => {
    apiMocks.getFournisseursDuBoard.mockRejectedValue(new Error('moteur injoignable'));
    canevas();
    await screen.findByText(/Les clés saisies n’ont pas pu être lues/);
    preparer();
    expect(await screen.findByTestId('board-confirmation')).toHaveTextContent(
      'Fournisseurs : choisis par le moteur au lancement.',
    );
  });

  it('Souverain inchangé : aucun choix de fournisseur, rien d’envoyé à ce titre', async () => {
    apiMocks.getFournisseursDuBoard.mockResolvedValue(CINQ_CLES);
    apiMocks.getOllamaStatus.mockResolvedValue({ available: true, models: [{ name: 'qwen2.5:3b', size: 2e9 }] });
    const onStart = canevas();
    await screen.findByTestId('board-fournisseurs');
    const souverain = screen.getByRole('radio', { name: /Souverain/ });
    await waitFor(() => expect(souverain).not.toHaveAttribute('aria-disabled'));
    fireEvent.click(souverain);
    await waitFor(() => expect(screen.queryByTestId('board-fournisseurs')).toBeNull());
    preparer();
    fireEvent.click(within(await screen.findByTestId('board-confirmation')).getByRole('button', { name: 'Confirmer et lancer' }));
    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({ mode: 'sovereign', fournisseurs: undefined }));
  });
});

it('Avis rapide prévient si un modèle choisi ou la synthèse échappe aux plafonds', async () => {
  apiMocks.getFournisseursDuBoard.mockResolvedValue({
    ...UNE_CLE,
    disponibles: [{ fournisseur: 'mistral', modele: 'premier', tarif_connu: true, modeles: [
      { id: 'premier', nom: 'Premier', tarif_connu: true },
      { id: 'hors-grille', nom: 'Hors grille', tarif_connu: false },
    ] }],
    synthese_modele: 'hors-grille', synthese_tarif_connu: false,
  });
  const lancer = canevas();
  await waitFor(() => expect(selectDe('Le Stratège').options).toHaveLength(2));
  fireEvent.change(selectDe('Le Stratège'), { target: { value: 'mistral|hors-grille' } });
  preparer();
  const carte = await screen.findByTestId('board-confirmation');
  expect(carte).toHaveTextContent('Avis rapide');
  expect(carte).toHaveTextContent('Jusqu’à six appels');
  expect(carte).toHaveTextContent(/tarif inconnu/i);
  const ligne = within(carte).getByText(/plafonds du jour et du mois/);
  expect(ligne).toHaveTextContent('Le Stratège');
  expect(ligne).toHaveTextContent('synthèse');
  expect(ligne).not.toHaveTextContent('Visionnaire');
  expect(lancer).not.toHaveBeenCalled();
});

it.each([{ disponibles: [] }, { disponibles: UNE_CLE.disponibles }])('explique le refus du principal ChatGPT avant tout accord, cas %#', async ({ disponibles }) => {
  apiMocks.getFournisseursDuBoard.mockResolvedValue({ ...UNE_CLE, disponibles, synthese: 'chatgpt' });
  const lancer = canevas();
  const alerte = await screen.findByText('L’abonnement ChatGPT est réservé au chat, choisis un service avec clé ou Ollama comme service principal pour utiliser le Board.');
  expect(alerte).toBeVisible();
  expect(screen.queryByText(/La synthèse est rédigée par ton service principal/)).toBeNull();
  expect(screen.getByRole('button', { name: /Ouvrir Paramètres/ })).toBeVisible();
  preparer();
  expect(await screen.findByTestId('board-fournisseurs')).toBeVisible();
  await waitFor(() => expect(apiMocks.getFournisseursDuBoard).toHaveBeenCalledTimes(2));
  expect(screen.queryByTestId('board-confirmation')).toBeNull();
  expect(lancer).not.toHaveBeenCalled();
});
