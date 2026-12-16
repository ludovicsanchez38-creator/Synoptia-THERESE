import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { BoardDecisionDetail, FinDebat } from '../../services/api/board';
import { BoardHistoryCard, BoardWorkspaceCanvas } from './BoardConversationCard';
import { fil, ouverture } from './exempleDebat.testUtils';
import type { BoardRunState } from './usePrototypeBoardData';

const run: BoardRunState = {
  status: 'idle', question: '', context: '', mode: 'cloud', phase: '', isSearchingWeb: false,
  advisors: {}, synthesis: null, decisionId: null, error: null,
};
const decision = {
  id: ouverture.debat_id, question: ouverture.sujet, context: 'Huit places', mode: ouverture.mode,
  created_at: ouverture.t, debat: true, confidence: 'medium', recommendation: 'Exemple',
};
const ouvrir = vi.fn();

it.each([
  ['arret', 'Débat arrêté'], ['interrompu', 'Débat interrompu'], ['erreur', 'Débat en erreur'],
  ['plafond', 'Débat arrêté par le contrôle des plafonds'], ['termine', 'Débat terminé'], [null, 'Débat en cours'],
] as const)('indique la fin %s dès la liste', (raison, texte) => {
  render(<BoardHistoryCard resource={{ status: 'ready', data: { advisors: [], decisions: [{ ...decision, raison }] }, error: null }}
    run={run} onRetry={vi.fn()} onOpenDecision={ouvrir} onNewBoard={vi.fn()} onOpenCurrent={vi.fn()} />);
  const ligne = screen.getByRole('button', { name: /Exemple fictif/ });
  expect(ligne).toHaveTextContent(texte);
  fireEvent.click(ligne);
  expect(ouvrir).toHaveBeenCalledWith(decision.id);
});

function detail(raison: FinDebat) {
  const cloture = fil.at(-2);
  if (cloture?.type !== 'parole' || !cloture.synthese) throw new Error('Synthèse absente');
  const data: BoardDecisionDetail = {
    ...decision, raison, opinions: [], synthesis: cloture.synthese,
    fil: raison === 'termine' ? fil : [...fil.slice(0, 40), { type: 'fin', t: ouverture.t, seq: 41, raison }],
  };
  return <BoardWorkspaceCanvas resource={{ status: 'ready', data: { advisors: [], decisions: [decision] }, error: null }}
    decisionResource={{ status: 'ready', data, error: null }} target={decision.id} run={run} onDelete={vi.fn()}
    onRetry={vi.fn()} onRetryDecision={vi.fn()} onStart={vi.fn()} onCancel={vi.fn()} onReset={vi.fn()} onOpenDecision={ouvrir} />;
}

it('retrouve l’intervention, le tarif inconnu et la fin sans inventer de conclusion à un débat arrêté', () => {
  render(detail('arret'));
  expect(screen.getByText('Huit places')).toBeVisible();
  expect(screen.getByRole('status')).toHaveTextContent('Débat arrêté');
  const zone = screen.getByRole('region', { name: 'Fil du débat' });
  expect(zone).toHaveAttribute('tabindex', '0');
  const journal = within(zone).getByRole('log');
  expect(journal.querySelector('[data-seq="39"]')).toHaveTextContent('Vous');
  expect(within(journal).getByText(/tarif inconnu/)).toBeVisible();
  expect(screen.queryByTestId('board-synthesis')).toBeNull();
  expect(screen.queryByRole('textbox')).toBeNull();
  expect(screen.getByRole('button', { name: 'Supprimer la décision' })).toHaveAccessibleDescription(ouverture.sujet);
  expect(screen.getByRole('button', { name: 'Exporter en Markdown' })).toBeVisible();
  expect(screen.getByRole('button', { name: 'Nouvelle question' })).toBeVisible();
});

it('relit la dernière parole de Thérèse et la synthèse structurée du débat terminé', () => {
  render(detail('termine'));
  expect(screen.getByRole('log')).toHaveTextContent('Le Stratège a manqué');
  expect(screen.getByTestId('board-synthesis')).toHaveTextContent('Consensus moyen');
  expect(screen.getByText('Date unique ou rendez-vous régulier ?')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Exporter en Markdown' })).toBeVisible();
});

it('ne conclut pas au dépassement du plafond dans le détail d’un refus de contrôle', () => {
  render(detail('plafond'));
  expect(screen.getByRole('status')).toHaveTextContent('Débat arrêté par le contrôle des plafonds');
  expect(screen.queryByText(/Plafond atteint/)).toBeNull();
});

it('permet de rouvrir le débat arrêté même après cinq décisions plus récentes', () => {
  const decisions = [
    ...Array.from({ length: 5 }, (_, i) => ({
      ...decision, debat: false, id: 'avis-' + i, question: 'Avis rapide ' + i,
    })),
    { ...decision, raison: 'arret' as const },
  ];
  const relire = vi.fn();
  render(<BoardHistoryCard resource={{ status: 'ready', data: { advisors: [], decisions }, error: null }}
    run={run} onRetry={vi.fn()} onOpenDecision={relire} onNewBoard={vi.fn()} onOpenCurrent={vi.fn()} sansActions />);
  expect(screen.getByText('6 décisions enregistrées')).toBeVisible();
  expect(screen.getAllByRole('button')).toHaveLength(6);
  fireEvent.click(screen.getByRole('button', { name: /Débat arrêté/ }));
  expect(relire).toHaveBeenCalledWith(decision.id);
});

it.each([
  ['Débat interrompu', 'interrompu'], ['Débat arrêté', 'arret'], ['Débat en cours', null],
] as const)('ne répète pas « %s » sous la question quand le moteur y a rangé le même motif', (motif, raison) => {
  const question = 'Faut-il ouvrir notre atelier le samedi matin ?';
  const ligne = { ...decision, question, raison, recommendation: motif + '.' };
  render(<BoardHistoryCard resource={{ status: 'ready', data: { advisors: [], decisions: [ligne] }, error: null }}
    run={run} onRetry={vi.fn()} onOpenDecision={ouvrir} onNewBoard={vi.fn()} onOpenCurrent={vi.fn()} sansActions />);
  expect(screen.getByRole('button', { name: motif + ' · ' + question })).toBeVisible();
  expect(screen.getAllByText(new RegExp(motif))).toHaveLength(1);
});

it('garde le motif précis de l’arrêt et les recommandations des autres décisions', () => {
  const decisions = [
    { ...decision, raison: 'plafond' as const, recommendation: 'Le plafond du jour est atteint.' },
    { ...decision, id: 'autre', raison: 'arret' as const, recommendation: 'Débat arrêté. Trois avis ont été reçus.' },
    { ...decision, id: 'avis', debat: false, recommendation: 'Débat interrompu.' },
  ];
  render(<BoardHistoryCard resource={{ status: 'ready', data: { advisors: [], decisions }, error: null }}
    run={run} onRetry={vi.fn()} onOpenDecision={ouvrir} onNewBoard={vi.fn()} onOpenCurrent={vi.fn()} sansActions />);
  for (const d of decisions) expect(screen.getByText(d.recommendation)).toBeVisible();
});
