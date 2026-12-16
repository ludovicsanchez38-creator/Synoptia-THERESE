import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { BoardDecisionDetail } from '../../services/api/board';
import { BoardWorkspaceCanvas } from './BoardConversationCard';
import { fil, ouverture } from './exempleDebat.testUtils';
import type { BoardRunState } from './usePrototypeBoardData';

const secours = 'Je n’ai pas pu produire la synthèse.';

function afficher(historique: boolean, disponible: boolean | undefined, texte: string) {
  const cloture = fil.at(-2);
  if (cloture?.type !== 'parole' || !cloture.synthese) throw new Error('Synthèse absente');
  const synthesis = { ...cloture.synthese, recommendation: texte, confidence: 'low' as const };
  const parole = {
    ...cloture, texte, synthese: synthesis,
    ...(disponible === undefined ? {} : { synthese_disponible: disponible }),
  };
  const journal = fil.map(e => e === cloture ? parole : e);
  const data: BoardDecisionDetail = {
    id: ouverture.debat_id, question: ouverture.sujet, context: '', mode: ouverture.mode,
    created_at: ouverture.t, debat: true,
    raison: 'termine', opinions: [], synthesis, fil: journal,
  };
  const run: BoardRunState = {
    status: 'complete', question: ouverture.sujet, context: '', mode: ouverture.mode,
    phase: '', isSearchingWeb: false, advisors: {}, error: null, decisionId: data.id, synthesis: null,
    debat: { fil: journal, intervenir: vi.fn(), arreter: vi.fn() },
  };
  render(<BoardWorkspaceCanvas resource={{ status: 'ready', data: { advisors: [], decisions: [] }, error: null }}
    decisionResource={{ status: 'ready', data, error: null }} target={historique ? data.id : 'current'}
    run={run} onOpenDecision={vi.fn()} onRetry={vi.fn()} onRetryDecision={vi.fn()}
    onStart={vi.fn()} onReset={vi.fn()} onCancel={vi.fn()} />);
  expect(screen.getByRole('log')).toHaveTextContent(texte);
  expect(screen.getByLabelText('Coût du débat')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Exporter en Markdown' })).toBeVisible();
}

for (const historique of [false, true]) {
  const vue = historique ? 'Historique' : 'Direct';
  it.each([
    [false, 'La synthèse est indisponible.'],
    [undefined, secours],
    [undefined, secours + ' Avis manqués : Le Stratège.'],
  ] as const)(vue + ' sans synthèse (%s), conserve le refus sans inventer de consensus pour « %s »', (disponible, texte) => {
    afficher(historique, disponible, texte);
    expect(screen.queryByTestId('board-synthesis')).toBeNull();
    expect(screen.queryByText('Consensus faible')).toBeNull();
    expect(screen.queryByText('Date unique ou rendez-vous régulier ?')).toBeNull();
  });

  it.each([
    [true, secours],
    [true, 'Tester une seule date.'],
    [undefined, 'Tester une seule date.'],
  ] as const)(vue + ' avec synthèse (%s), préserve un vrai consensus faible pour « %s »', (disponible, texte) => {
    afficher(historique, disponible, texte);
    expect(screen.getByTestId('board-synthesis')).toHaveTextContent('Consensus faible');
  });
}
