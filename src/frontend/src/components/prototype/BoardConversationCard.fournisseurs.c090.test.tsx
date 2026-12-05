/**
 * THÉRÈSE 0.90, lot B : le parcours « Décider » montre aussi, avant le
 * lancement, qui reçoit la question, et envoie ce choix au moteur. Même
 * choix gardé que le panneau Décision (lib/fournisseursDuBoard.ts).
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiMocks = vi.hoisted(() => ({ getFournisseursDuBoard: vi.fn() }));

vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, ...apiMocks };
});
vi.mock('../../lib/modeDuBoardParDefaut', () => ({ modeDuBoardParDefaut: () => Promise.resolve('cloud') }));

import { BoardWorkspaceCanvas } from './BoardConversationCard';
import type { BoardRunState, BoardWorkspaceData } from './usePrototypeBoardData';

const ROLES = ['analyst', 'strategist', 'devil', 'pragmatic', 'visionary'];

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
  vi.mocked(window.localStorage.getItem).mockReturnValue(null);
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
