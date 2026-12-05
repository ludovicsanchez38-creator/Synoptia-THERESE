/**
 * THÉRÈSE 0.90, lot 4, Q6 de Ludo (05/12) : Décider et le Board complet ne
 * font plus qu'un écran Décision, dans son volet.
 *
 * L'écran est le canevas du parcours Décider, enrichi de ce que seul le
 * Board complet avait : la sonde Ollama (Souverain grisé avec sa raison,
 * « Vérifier Ollama »), le modèle local de chaque conseiller envoyé au
 * moteur, la suppression d'une décision avec confirmation, les avis longs
 * repliés, la note d'attente du mode souverain. L'historique vit sous la
 * question ; la carte Décider de la colonne ouvre ce même écran.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const board = vi.hoisted(() => ({
  listAdvisors: vi.fn(),
  listBoardDecisions: vi.fn(),
  getBoardDecision: vi.fn(),
  deleteBoardDecision: vi.fn(),
  getFournisseursDuBoard: vi.fn(),
  streamDeliberation: vi.fn(),
}));
const config = vi.hoisted(() => ({ getOllamaStatus: vi.fn() }));

vi.mock('../../services/api/board', async () => {
  const reel = await vi.importActual<typeof import('../../services/api/board')>('../../services/api/board');
  return { ...reel, ...board };
});
vi.mock('../../services/api/config', async () => {
  const reel = await vi.importActual<typeof import('../../services/api/config')>('../../services/api/config');
  return { ...reel, ...config };
});
vi.mock('../../lib/modeDuBoardParDefaut', () => ({ modeDuBoardParDefaut: () => Promise.resolve('cloud') }));

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { runAction } from '../../lib/actionRegistry';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { BoardWorkspaceCanvas } from './BoardConversationCard';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';
import type { BoardRunState } from './usePrototypeBoardData';

const ROLES = ['analyst', 'strategist', 'devil', 'pragmatic', 'visionary'];
const CONSEILLERS = ROLES.map((role, i) => ({
  role, name: ["L'Analyste", 'Le Stratège', "L'Avocat du Diable", 'Le Pragmatique', 'Le Visionnaire'][i],
  emoji: '', color: '', personality: ['Données & Chiffres', 'Vision long terme', 'Contre-arguments', 'Faisabilité', 'Innovation'][i],
}));
const SYNTHESE = {
  consensus_points: ['Tester'], divergence_points: [], recommendation: 'Lancer un pilote réel.',
  confidence: 'high' as const, next_steps: ['Définir le périmètre'],
};
const DECISION = {
  id: 'decision-1', question: 'Faut-il ouvrir un second atelier ?', context: 'Trésorerie juste',
  opinions: [{ role: 'analyst', name: "L'Analyste", emoji: '', content: 'Mesurer avant d’étendre.' }],
  synthesis: SYNTHESE, mode: 'cloud', created_at: '2026-12-01T10:00:00Z',
};
const RESUME = {
  id: DECISION.id, question: DECISION.question, context: DECISION.context,
  recommendation: SYNTHESE.recommendation, confidence: 'high', mode: 'cloud', created_at: DECISION.created_at,
};
const idleRun: BoardRunState = {
  status: 'idle', question: '', context: '', mode: 'cloud', phase: '', isSearchingWeb: false,
  advisors: {}, synthesis: null, decisionId: null, error: null,
};

beforeEach(() => {
  vi.clearAllMocks();
  _clearEscapeHandlers();
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useNavigationStore.setState(useNavigationStore.getInitialState());
  usePersonalisationStore.setState({ modulesMasques: [], barreRepliee: false, skipDashboard: false });
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
  vi.mocked(window.localStorage.getItem).mockReturnValue(null);
  board.listAdvisors.mockResolvedValue(CONSEILLERS);
  board.listBoardDecisions.mockResolvedValue([RESUME]);
  board.getBoardDecision.mockResolvedValue(DECISION);
  board.deleteBoardDecision.mockResolvedValue(undefined);
  board.getFournisseursDuBoard.mockResolvedValue({
    disponibles: [{ fournisseur: 'mistral', modele: 'modele-mistral' }],
    par_defaut: Object.fromEntries(ROLES.map((r) => [r, 'mistral'])), historiques: {}, synthese: 'mistral',
  });
  config.getOllamaStatus.mockResolvedValue({ available: false, models: [] });
});

async function laisserPasser() {
  for (let tour = 0; tour < 8; tour++) await act(async () => { await Promise.resolve(); });
}

function ecranDecision() {
  return screen.getByTestId('volet-decision');
}

describe('Q6 : un seul écran Décision', () => {
  it('le bouton Décision montre la question, l’accroche et l’historique, sous un seul en-tête', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { runAction('board.open'); });
    await laisserPasser();
    const ecran = ecranDecision();
    expect(within(ecran).getByLabelText('Question stratégique')).toBeInTheDocument();
    expect(within(ecran).getByText('Convoque ton Board')).toBeInTheDocument();
    expect(within(ecran).getAllByRole('heading', { name: 'Décision' })).toHaveLength(1);
    const historique = await within(ecran).findByRole('region', { name: 'Décisions précédentes' });
    expect(within(historique).getByText(DECISION.question)).toBeInTheDocument();
    // Aucun second écran : ni le parcours à part, ni l'ancienne fenêtre.
    expect(document.querySelector('[role="region"][data-volet="board"]')).toBeNull();
    expect(screen.queryByTestId('board-panel')).toBeNull();
  });

  it('une décision de l’historique s’ouvre dans le même écran ; « Nouvelle question » y ramène', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { runAction('board.open'); });
    await laisserPasser();
    const historique = await within(ecranDecision()).findByRole('region', { name: 'Décisions précédentes' });
    await act(async () => { fireEvent.click(within(historique).getByText(DECISION.question)); });
    await laisserPasser();
    expect(board.getBoardDecision).toHaveBeenCalledWith('decision-1');
    expect(within(ecranDecision()).getByTestId('board-decision-detail')).toBeInTheDocument();
    await act(async () => { fireEvent.click(within(ecranDecision()).getByRole('button', { name: 'Nouvelle question' })); });
    expect(within(ecranDecision()).getByLabelText('Question stratégique')).toBeInTheDocument();
  });

  it('supprimer une décision demande confirmation, puis l’historique se relit', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { runAction('board.open'); });
    await laisserPasser();
    const historique = await within(ecranDecision()).findByRole('region', { name: 'Décisions précédentes' });
    await act(async () => { fireEvent.click(within(historique).getByText(DECISION.question)); });
    await laisserPasser();
    await act(async () => { fireEvent.click(within(ecranDecision()).getByRole('button', { name: 'Supprimer la décision' })); });
    expect(board.deleteBoardDecision).not.toHaveBeenCalled();
    const confirmation = within(ecranDecision()).getByRole('group', { name: 'Confirmer la suppression' });
    expect(document.activeElement).toBe(within(confirmation).getByRole('button', { name: 'Conserver la décision' }));
    board.listBoardDecisions.mockResolvedValue([]);
    await act(async () => { fireEvent.click(within(confirmation).getByRole('button', { name: 'Supprimer définitivement' })); });
    await laisserPasser();
    expect(board.deleteBoardDecision).toHaveBeenCalledWith('decision-1');
    expect(within(ecranDecision()).getByLabelText('Question stratégique')).toBeInTheDocument();
    expect(await within(ecranDecision()).findByText('Aucune décision enregistrée')).toBeInTheDocument();
  });

  it('la carte Décider de la colonne ouvre ce même écran, pas un second', async () => {
    window.history.replaceState({}, '', '/?interface=conversation-canvas&scenario=board');
    render(<ConversationCanvasPrototype />);
    await laisserPasser();
    const carte = screen.getByTestId('board-history-card');
    await act(async () => { fireEvent.click(within(carte).getByRole('button', { name: 'Nouvelle question' })); });
    await laisserPasser();
    expect(ecranDecision()).toBeVisible();
    expect(screen.getAllByTestId('board-new-form')).toHaveLength(1);
  });
});

describe('Q6 : ce que l’écran reprend du Board complet', () => {
  function canevas(onStart = vi.fn().mockResolvedValue(undefined), run: BoardRunState = idleRun) {
    render(<BoardWorkspaceCanvas
      resource={{ status: 'ready', data: { advisors: CONSEILLERS as never, decisions: [] }, error: null }}
      decisionResource={null} run={run} target="new-board" onRetry={vi.fn()} onRetryDecision={vi.fn()}
      onStart={onStart} onCancel={vi.fn()} onReset={vi.fn()}
    />);
    return onStart;
  }

  it('Ollama absent : Souverain grisé avec sa raison ; « Vérifier Ollama » le rend possible', async () => {
    canevas();
    const souverain = screen.getByRole('radio', { name: /Souverain/ });
    await waitFor(() => expect(screen.getByText(/Souverain indisponible : Ollama ne répond pas sur cette machine/)).toBeInTheDocument());
    expect(souverain).toHaveAttribute('aria-disabled', 'true');
    expect(souverain).toHaveAccessibleDescription(/Souverain indisponible/);
    fireEvent.click(souverain);
    expect(souverain).toHaveAttribute('aria-checked', 'false');

    config.getOllamaStatus.mockResolvedValue({ available: true, models: [{ name: 'gemma3:12b', size: 8e9 }, { name: 'qwen2.5:3b', size: 2e9 }] });
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Vérifier Ollama' })); });
    await waitFor(() => expect(souverain).not.toHaveAttribute('aria-disabled'));
    fireEvent.click(souverain);
    expect(souverain).toHaveAttribute('aria-checked', 'true');
  });

  it('Souverain : le modèle local de chaque conseiller, le plus petit par défaut, part au moteur', async () => {
    config.getOllamaStatus.mockResolvedValue({ available: true, models: [{ name: 'gemma3:12b', size: 8e9 }, { name: 'qwen2.5:3b', size: 2e9 }] });
    const onStart = canevas();
    const souverain = screen.getByRole('radio', { name: /Souverain/ });
    await waitFor(() => expect(souverain).not.toHaveAttribute('aria-disabled'));
    fireEvent.click(souverain);
    const modeles = screen.getByTestId('board-modeles-locaux');
    expect((within(modeles).getByLabelText("L'Analyste") as HTMLSelectElement).value).toBe('qwen2.5:3b');
    fireEvent.change(within(modeles).getByLabelText('Le Visionnaire'), { target: { value: 'gemma3:12b' } });

    fireEvent.change(screen.getByLabelText('Question stratégique'), { target: { value: 'Faut-il ouvrir un second atelier ?' } });
    fireEvent.click(screen.getByRole('button', { name: 'Préparer la délibération' }));
    const confirmation = await screen.findByTestId('board-confirmation');
    expect(within(confirmation).getByRole('list', { name: 'Modèles locaux des conseillers' })).toHaveTextContent('Le Visionnaire : gemma3:12b');
    fireEvent.click(within(confirmation).getByRole('button', { name: 'Confirmer et lancer' }));
    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({
      mode: 'sovereign',
      ollama_models: { analyst: 'qwen2.5:3b', strategist: 'qwen2.5:3b', devil: 'qwen2.5:3b', pragmatic: 'qwen2.5:3b', visionary: 'gemma3:12b' },
    }));
  });

  it('la personnalité de chaque conseiller est dite sous son nom', async () => {
    canevas();
    expect(screen.getByText('Données & Chiffres')).toBeInTheDocument();
    expect(screen.getByText('Contre-arguments')).toBeInTheDocument();
    await laisserPasser();
  });

  it('un avis long se replie, « Voir plus » le déplie ; le mode souverain dit son attente', async () => {
    const long = 'Une analyse détaillée. '.repeat(60);
    canevas(undefined, {
      ...idleRun, status: 'running', mode: 'sovereign', question: 'Faut-il ouvrir un second atelier ?',
      advisors: { analyst: { role: 'analyst', name: "L'Analyste", emoji: '', content: long, isRunning: false, isComplete: true } } as never,
    });
    expect(screen.getByTestId('board-note-souveraine')).toHaveTextContent('Un modèle local peut prendre une minute');
    const voirPlus = screen.getByRole('button', { name: 'Voir plus' });
    expect(voirPlus).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(voirPlus);
    expect(screen.getByRole('button', { name: 'Réduire' })).toHaveAttribute('aria-expanded', 'true');
    await laisserPasser();
  });
});
