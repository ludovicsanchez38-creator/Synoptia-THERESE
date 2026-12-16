import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

// Q6 (05/12) : l'écran Décision unique sonde Ollama comme le Board complet ;
// Souverain n'est proposé que si un modèle local répond.
vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, getOllamaStatus: vi.fn().mockResolvedValue({ available: true, models: [{ name: 'qwen2.5:3b', size: 2e9 }] }) };
});
import type { AdvisorInfo, BoardDecisionDetail } from '../../services/api/board';
import { BoardHistoryCard, BoardWorkspaceCanvas } from './BoardConversationCard';
import type { BoardRunState, BoardWorkspaceData } from './usePrototypeBoardData';

const advisors: AdvisorInfo[] = [
  { role: 'analyst', name: "L'Analyste", emoji: '', color: '#22D3EE', personality: 'Données' },
  { role: 'strategist', name: 'Le Stratège', emoji: '', color: '#A855F7', personality: 'Vision' },
  { role: 'devil', name: "L'Avocat du Diable", emoji: '', color: '#EF4444', personality: 'Risques' },
  { role: 'pragmatic', name: 'Le Pragmatique', emoji: '', color: '#F59E0B', personality: 'Faisabilité' },
  { role: 'visionary', name: 'Le Visionnaire', emoji: '', color: '#E11D8D', personality: 'Innovation' },
];

const synthesis = {
  consensus_points: ['Tester'], divergence_points: ['Budget'], recommendation: 'Lancer un pilote réel.',
  confidence: 'high' as const, next_steps: ['Définir le périmètre'],
};

const decision: BoardDecisionDetail = {
  id: 'decision-1', question: 'Faut-il lancer un pilote maintenant ?', context: 'Budget limité',
  opinions: [{ role: 'analyst', name: "L'Analyste", emoji: '', content: 'Mesurer avant extension.' }],
  synthesis, mode: 'sovereign', created_at: '2026-07-13T10:00:00Z',
};

const idleRun: BoardRunState = {
  status: 'idle', question: '', context: '', mode: 'cloud', phase: '', isSearchingWeb: false,
  advisors: {}, synthesis: null, decisionId: null, error: null,
};

const workspace: BoardWorkspaceData = {
  advisors,
  decisions: [{
    id: decision.id, question: decision.question, context: decision.context,
    recommendation: synthesis.recommendation, confidence: 'high', mode: 'sovereign',
    created_at: decision.created_at,
  }],
};

describe('Board 0.40 conversationnel', () => {
  beforeEach(() => vi.clearAllMocks());

  it('affiche l’historique réel et ouvre la décision par son identifiant', () => {
    const onOpenDecision = vi.fn();
    render(<BoardHistoryCard
      resource={{ status: 'ready', data: workspace, error: null }} run={idleRun}
      onRetry={vi.fn()} onOpenDecision={onOpenDecision} onNewBoard={vi.fn()}
      onOpenCurrent={vi.fn()} onOpenClassic={vi.fn()}
    />);

    expect(screen.getByText(decision.question)).toBeInTheDocument();
    expect(screen.getByText(synthesis.recommendation)).toBeInTheDocument();
    expect(screen.queryByText(/ÉCLORE/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByText(decision.question));
    expect(onOpenDecision).toHaveBeenCalledWith(decision.id);
  });

  it('demande une confirmation explicite et trace le consentement avant le cloud', async () => {
    const onStart = vi.fn().mockResolvedValue(undefined);
    render(<BoardWorkspaceCanvas
      resource={{ status: 'ready', data: workspace, error: null }} decisionResource={null}
      run={idleRun} target="new-board" onRetry={vi.fn()} onRetryDecision={vi.fn()}
      onStart={onStart} onCancel={vi.fn()} onReset={vi.fn()} onOpenClassic={vi.fn()}
    />);

    fireEvent.change(screen.getByLabelText('Question stratégique'), {
      target: { value: 'Faut-il lancer un pilote maintenant ?' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Préparer la délibération' }));
    // 0.90, lot B : en Cloud, les clés sont relues avant la confirmation.
    expect(await screen.findByTestId('board-confirmation')).toHaveTextContent('Jusqu’à six appels au service d’IA');
    expect(screen.getByTestId('board-confirmation')).toHaveTextContent('Faut-il lancer un pilote maintenant ?');
    expect(screen.getByLabelText('Question stratégique')).toBeDisabled();
    expect(screen.getByLabelText('Contexte du Board')).toBeDisabled();
    expect(screen.getByRole('radio', { name: /Souverain/ })).toBeDisabled();
    expect(onStart).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Confirmer et lancer' }));
    // Consentement v2 (revue 0.40) : finalité llm, clé board.
    expect(window.localStorage.setItem).toHaveBeenCalledWith(
      'therese-cloud-consent', expect.stringContaining('"llm:board"'),
    );
    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({ mode: 'cloud' }));
  });

  it('B-1463 : en Souverain, la confirmation ne parle pas du cloud', async () => {
    // Recette P-146, lot 4 : la carte reprenait « Le mode cloud transmet la
    // question… » sous un lancement 100 % local (B-642 n'avait corrigé que
    // BoardPanel).
    render(<BoardWorkspaceCanvas
      resource={{ status: 'ready', data: workspace, error: null }} decisionResource={null}
      run={idleRun} target="new-board" onRetry={vi.fn()} onRetryDecision={vi.fn()}
      onStart={vi.fn()} onCancel={vi.fn()} onReset={vi.fn()} onOpenClassic={vi.fn()}
    />);
    await waitFor(() => expect(screen.getByRole('radio', { name: /Souverain/ })).not.toHaveAttribute('aria-disabled'));
    fireEvent.click(screen.getByRole('radio', { name: /Souverain/ }));
    fireEvent.change(screen.getByLabelText('Question stratégique'), {
      target: { value: 'Faut-il embaucher un apprenti ?' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Préparer la délibération' }));
    const bloc = screen.getByTestId('board-confirmation');
    expect(bloc).not.toHaveTextContent('Le mode cloud transmet');
    expect(bloc).toHaveTextContent('Tout reste sur cette machine');
  });

  it('réserve l’annulation d’un Board engagé à une confirmation dédiée', () => {
    const onCancel = vi.fn();
    const runningRun: BoardRunState = {
      ...idleRun,
      status: 'running',
      question: 'Faut-il lancer le pilote ?',
      phase: 'Consultation des conseillers',
    };
    render(<BoardWorkspaceCanvas
      resource={{ status: 'ready', data: workspace, error: null }} decisionResource={null}
      run={runningRun} target="current" onRetry={vi.fn()} onRetryDecision={vi.fn()}
      onStart={vi.fn()} onCancel={onCancel} onReset={vi.fn()} onOpenClassic={vi.fn()}
    />);

    fireEvent.click(screen.getByRole('button', { name: 'Annuler la délibération' }));
    expect(screen.getByTestId('board-cancel-confirmation')).toBeInTheDocument();
    expect(onCancel).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer l’annulation' }));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it('rend le détail sauvegardé sans inventer les providers historiques', () => {
    render(<BoardWorkspaceCanvas
      resource={{ status: 'ready', data: workspace, error: null }}
      decisionResource={{ status: 'ready', data: decision, error: null }}
      run={idleRun} target={decision.id} onRetry={vi.fn()} onRetryDecision={vi.fn()}
      onStart={vi.fn()} onCancel={vi.fn()} onReset={vi.fn()} onOpenClassic={vi.fn()}
    />);

    expect(screen.getByTestId('board-decision-detail')).toHaveTextContent('Mesurer avant extension.');
    expect(screen.getByTestId('board-decision-detail')).toHaveTextContent('Lancer un pilote réel.');
    expect(screen.queryByText(/anthropic|openai|gemini/i)).not.toBeInTheDocument();
  });

  it('rend le Markdown des avis sauvegardés au lieu de ses marqueurs', () => {
    const markdownDecision: BoardDecisionDetail = {
      ...decision,
      opinions: [{
        ...decision.opinions[0],
        content: '### Points de vigilance\n\n- **Budget** à borner\n- Délai à confirmer',
      }],
    };
    render(<BoardWorkspaceCanvas
      resource={{ status: 'ready', data: workspace, error: null }}
      decisionResource={{ status: 'ready', data: markdownDecision, error: null }}
      run={idleRun} target={decision.id} onRetry={vi.fn()} onRetryDecision={vi.fn()}
      onStart={vi.fn()} onCancel={vi.fn()} onReset={vi.fn()} onOpenClassic={vi.fn()}
    />);

    const titreAvis = screen.getByRole('heading', { name: 'Points de vigilance' });
    expect(titreAvis).toBeInTheDocument();
    const carteAvis = titreAvis.closest('section');
    expect(carteAvis).not.toBeNull();
    expect(within(carteAvis as HTMLElement).getByText('Budget').tagName).toBe('STRONG');
    expect(carteAvis?.querySelectorAll('li')).toHaveLength(2);
    expect(screen.getByTestId('board-decision-detail')).not.toHaveTextContent('###');
    expect(screen.getByTestId('board-decision-detail')).not.toHaveTextContent('**');
  });

  it('qualifie le consensus, pas une fiabilité factuelle', () => {
    render(<BoardHistoryCard
      resource={{ status: 'ready', data: workspace, error: null }} run={idleRun}
      onRetry={vi.fn()} onOpenDecision={vi.fn()} onNewBoard={vi.fn()}
      onOpenCurrent={vi.fn()} onOpenClassic={vi.fn()}
    />);
    expect(screen.getByText(/Consensus élevé/)).toBeInTheDocument();
    expect(screen.queryByText(/Confiance élevée/)).toBeNull();
  });

  it('B-1176 (a), repris de BoardPanel : l’historique dit les trois consensus en français', () => {
    const troisDecisions: BoardWorkspaceData = {
      advisors,
      decisions: (['high', 'medium', 'low'] as const).map((confidence, i) => ({
        id: `decision-${confidence}`, question: `Question ${i + 1} ?`, context: '',
        recommendation: `Recommandation ${i + 1}`, confidence, mode: 'cloud',
        created_at: `2026-09-2${i}T10:00:00Z`,
      })),
    };
    render(<BoardHistoryCard
      resource={{ status: 'ready', data: troisDecisions, error: null }} run={idleRun}
      onRetry={vi.fn()} onOpenDecision={vi.fn()} onNewBoard={vi.fn()}
      onOpenCurrent={vi.fn()} onOpenClassic={vi.fn()}
    />);
    expect(screen.getAllByText(/^Consensus /).map((n) => n.textContent)).toEqual(['Consensus élevé', 'Consensus moyen', 'Consensus faible']);
    expect(screen.queryByText(/\b(high|medium|low)\b/)).toBeNull();
  });

  it('présente les extraits du moteur, pas des pages consultées', () => {
    const withSources: BoardDecisionDetail = {
      ...decision,
      web_sources: [{ title: 'Article', url: 'https://exemple.test/a', snippet: 'Extrait' }],
    };
    render(<BoardWorkspaceCanvas
      resource={{ status: 'ready', data: workspace, error: null }}
      decisionResource={{ status: 'ready', data: withSources, error: null }}
      run={idleRun} target={decision.id} onRetry={vi.fn()} onRetryDecision={vi.fn()}
      onStart={vi.fn()} onCancel={vi.fn()} onReset={vi.fn()} onOpenClassic={vi.fn()}
    />);
    expect(screen.getByText(/Extraits du moteur de recherche/)).toBeInTheDocument();
    expect(screen.queryByText(/Sources web consultées/)).toBeNull();
    expect(screen.getByText('Article')).toBeInTheDocument();
  });

  it('au plafond de page, n’affirme pas le total des décisions', () => {
    const plein = {
      ...workspace,
      decisions: Array.from({ length: 30 }, (_, i) => ({
        ...workspace.decisions[0],
        id: `d-${i}`,
        question: `Question ${i}`,
      })),
    };
    render(<BoardHistoryCard
      resource={{ status: 'ready', data: plein, error: null }} run={idleRun}
      onRetry={vi.fn()} onOpenDecision={vi.fn()} onNewBoard={vi.fn()}
      onOpenCurrent={vi.fn()} onOpenClassic={vi.fn()}
    />);
    expect(screen.getByText(/30 décisions chargées \(total non mesuré\)/)).toBeInTheDocument();
  });
});

it('relit les coûts Cloud et locaux de 0.91 et distingue les tarifs inconnus d’Avis rapide', () => {
  const contenu = (mode: string, cost_eur: number | null, tarif_connu?: boolean) => (
    <BoardWorkspaceCanvas resource={{ status: 'ready', data: workspace, error: null }}
      decisionResource={{ status: 'ready', error: null, data: {
        ...decision, mode,
        opinions: [{ ...decision.opinions[0], provider: 'service', model: 'exemple', cost_eur, tarif_connu }],
        synthesis_usage: { provider: 'service', model: 'principal', cost_eur, tarif_connu },
      } }}
      run={idleRun} target={decision.id} onRetry={vi.fn()} onRetryDecision={vi.fn()}
      onStart={vi.fn()} onCancel={vi.fn()} onReset={vi.fn()} />
  );
  const { rerender } = render(contenu('cloud', 0.1234));
  expect(screen.getAllByText(/0\.1234 \$/)).toHaveLength(2);
  rerender(contenu('sovereign', 0));
  expect(screen.getAllByText(/0\.0000 \$/)).toHaveLength(2);
  rerender(contenu('cloud', null, false));
  expect(screen.getAllByText(/tarif inconnu/)).toHaveLength(2);
  expect(screen.queryByText(/0\.00/)).toBeNull();
  rerender(contenu('sovereign', 0, true));
  expect(screen.getAllByText(/local, sans coût/)).toHaveLength(2);
  expect(screen.queryByText(/\$/)).toBeNull();
});

it('dit le tarif inconnu des deux appels dès le retour du flux', () => {
  const run: BoardRunState = {
    ...idleRun, status: 'complete', mode: 'cloud', synthesis,
    advisors: { analyst: {
      role: 'analyst', name: "L'Analyste", provider: 'service', model: 'exemple', content: 'Oui.',
      isRunning: false, isComplete: true, cost_eur: null, tarif_connu: false,
    } },
    synthesisUsage: { cost_eur: null, tarif_connu: false },
  };
  render(<BoardWorkspaceCanvas resource={{ status: 'ready', data: workspace, error: null }}
    decisionResource={null} run={run} target="current" onRetry={vi.fn()} onRetryDecision={vi.fn()}
    onStart={vi.fn()} onCancel={vi.fn()} onReset={vi.fn()} />);
  expect(screen.getAllByText(/tarif inconnu/)).toHaveLength(2);
  expect(screen.queryByText(/0\.00/)).toBeNull();
});

const syntheseLocale = { provider: 'ollama', model: 'qwen2.5:3b', local: true, cost_eur: 0, tarif_connu: true };
const avisCloud = { ...decision.opinions[0], provider: 'service', model: 'exemple', cost_eur: 0.1234, tarif_connu: true };

it('distingue la synthèse locale des avis Cloud dès la fin du flux', () => {
  const run: BoardRunState = {
    ...idleRun, status: 'complete', mode: 'cloud', synthesis,
    advisors: { analyst: { ...avisCloud, isRunning: false, isComplete: true } },
    synthesisUsage: syntheseLocale,
  };
  render(<BoardWorkspaceCanvas resource={{ status: 'ready', data: workspace, error: null }}
    decisionResource={null} run={run} target="current" onRetry={vi.fn()} onRetryDecision={vi.fn()}
    onStart={vi.fn()} onCancel={vi.fn()} onReset={vi.fn()} />);
  expect(screen.getByText('Synthèse · local, sans coût')).toBeVisible();
  expect(screen.getByText(/0\.1234 \$/)).toBeVisible();
  expect(screen.queryByText(/0\.0000 \$/)).toBeNull();
});

it('relit une synthèse Ollama en Cloud sans supposer que le serveur était local', () => {
  const contenu = (usage: BoardDecisionDetail['synthesis_usage']) => (
    <BoardWorkspaceCanvas resource={{ status: 'ready', data: workspace, error: null }}
      decisionResource={{ status: 'ready', error: null, data: {
        ...decision, mode: 'cloud', opinions: [avisCloud], synthesis_usage: usage,
      } }}
      run={idleRun} target={decision.id} onRetry={vi.fn()} onRetryDecision={vi.fn()}
      onStart={vi.fn()} onCancel={vi.fn()} onReset={vi.fn()} />
  );
  const { rerender } = render(contenu({ ...syntheseLocale, local: false, cost_eur: null, tarif_connu: false }));
  expect(screen.getByText(/Synthèse.*tarif inconnu/)).toBeVisible();
  expect(screen.queryByText(/local, sans coût/)).toBeNull();
  rerender(contenu({ provider: 'ollama', model: 'ancien', cost_eur: 0 }));
  expect(screen.getByText(/ancien.*0\.0000 \$/)).toBeVisible();
  rerender(contenu(syntheseLocale));
  expect(screen.getByText(/Synthèse.*qwen2.5:3b.*local, sans coût/)).toBeVisible();
  expect(screen.getByText(/0\.1234 \$/)).toBeVisible();
  expect(screen.queryByText(/0\.0000 \$/)).toBeNull();
});
