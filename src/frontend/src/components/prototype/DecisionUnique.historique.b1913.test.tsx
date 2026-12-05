/**
 * B-1913, reprise sur l'écran Décision unique de la 0.90 (Q6), après le
 * retrait de `BoardPanel` et de ses essais (Q7 des personas, 05/12) : ouvrir
 * une décision et la supprimer restent des interactions distinctes. La
 * preuve d'origine (`BoardPanel.interactionsHistorique.b1913.test.tsx`)
 * vérifiait que les commandes de suppression n'étaient pas imbriquées dans
 * l'entrée qui ouvre la décision, que « Conserver la décision » ne
 * supprimait rien et que l'entrée s'ouvrait ensuite.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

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
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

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


it('B-1913 : la décision et ses commandes de suppression sont des interactions distinctes', async () => {
  render(<ConversationCanvasPrototype />);
  await act(async () => { runAction('board.open'); });
  await laisserPasser();
  const historique = await within(ecranDecision()).findByRole('region', { name: 'Décisions précédentes' });
  const ouvrir = within(historique).getByRole('button', { name: new RegExp(DECISION.question) });
  // Dans l'historique, l'entrée ouvre ; aucune commande de suppression ne s'y loge.
  expect(within(historique).queryAllByRole('button', { name: /Supprimer|Conserver/ })).toHaveLength(0);
  expect(ouvrir.querySelector('button, a, [role="button"]')).toBeNull();

  await act(async () => { fireEvent.click(ouvrir); });
  await laisserPasser();
  expect(board.getBoardDecision).toHaveBeenCalledWith('decision-1');
  const detail = within(ecranDecision()).getByTestId('board-decision-detail');
  const supprimer = within(detail).getByRole('button', { name: 'Supprimer la décision' });
  expect(supprimer.querySelector('button, a, [role="button"]')).toBeNull();

  await act(async () => { fireEvent.click(supprimer); });
  const confirmation = within(detail).getByRole('group', { name: 'Confirmer la suppression' });
  const conserver = within(confirmation).getByRole('button', { name: 'Conserver la décision' });
  const confirmer = within(confirmation).getByRole('button', { name: 'Supprimer définitivement' });
  expect(conserver).not.toContainElement(confirmer);
  expect(confirmer).not.toContainElement(conserver);
  await act(async () => { fireEvent.click(conserver); });
  expect(board.deleteBoardDecision).not.toHaveBeenCalled();
  // La décision reste ouverte, et la suppression se propose de nouveau.
  expect(within(detail).getByRole('button', { name: 'Supprimer la décision' })).toBeInTheDocument();
});
