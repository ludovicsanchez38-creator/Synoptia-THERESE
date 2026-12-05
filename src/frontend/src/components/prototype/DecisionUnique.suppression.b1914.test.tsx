/**
 * B-1914, reprise sur l'écran Décision unique de la 0.90 (Q6), après le
 * retrait de `BoardPanel` et de ses essais (Q7 des personas, 05/12) : la
 * suppression d'une décision est visible sans survol et identifie la
 * décision. La preuve d'origine
 * (`BoardPanel.visibiliteSuppression.b1914.test.tsx`) compilait les classes
 * Tailwind du bouton hors variantes (`hover:`…) et exigeait une opacité de
 * 1, le nom « Supprimer la décision » et la question pour description.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { compile } from 'tailwindcss';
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


it('B-1914 : la suppression est visible sans survol et identifie la décision', async () => {
  render(<ConversationCanvasPrototype />);
  await act(async () => { runAction('board.open'); });
  await laisserPasser();
  const historique = await within(ecranDecision()).findByRole('region', { name: 'Décisions précédentes' });
  await act(async () => { fireEvent.click(within(historique).getByRole('button', { name: new RegExp(DECISION.question) })); });
  await laisserPasser();
  const detail = within(ecranDecision()).getByTestId('board-decision-detail');
  const supprimer = within(detail).getByRole('button', { name: 'Supprimer la décision' });

  const tailwind = await compile('@tailwind utilities;');
  const style = document.createElement('style');
  style.textContent = tailwind.build([...supprimer.classList].filter((classe) => !classe.includes(':')));
  document.head.append(style);
  try {
    const opacite = getComputedStyle(supprimer).opacity;
    const valeur = !opacite ? 1 : opacite.endsWith('%') ? parseFloat(opacite) / 100 : Number(opacite);
    expect(valeur).toBe(1);
    expect(supprimer).toHaveAccessibleName('Supprimer la décision');
    expect(supprimer).toHaveAccessibleDescription(DECISION.question);
  } finally {
    style.remove();
  }
});
