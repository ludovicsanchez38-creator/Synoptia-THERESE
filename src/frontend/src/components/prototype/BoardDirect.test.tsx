import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { BoardWorkspaceCanvas } from './BoardConversationCard';
import { fil, ouverture } from './exempleDebat.testUtils';
import type { BoardRunState } from './usePrototypeBoardData';

const intervenir = vi.fn().mockResolvedValue(undefined);
const arreter = vi.fn().mockResolvedValue(undefined);
const masquer = vi.fn();
const reposer = vi.fn();

function direct(nombre: number, erreur: string | null = null) {
  const run: BoardRunState = {
    status: nombre === fil.length ? 'complete' : 'running', question: ouverture.sujet, context: 'Huit places',
    mode: 'cloud', phase: 'Débat en cours', advisors: {}, isSearchingWeb: false, error: erreur,
    decisionId: ouverture.debat_id, synthesis: null, debat: { fil: fil.slice(0, nombre), intervenir, arreter },
  };
  return <BoardWorkspaceCanvas resource={{ status: 'ready', data: { advisors: [], decisions: [] }, error: null }}
    decisionResource={null} target="current" run={run} onOpenDecision={vi.fn()} onRetry={vi.fn()}
    onRetryDecision={vi.fn()} onStart={vi.fn()} onReset={reposer} onCancel={vi.fn()} onHide={masquer} />;
}

it('permet l’arrêt dès le lancement et continue à montrer les commandes pendant une coupure', () => {
  const { rerender } = render(direct(0));
  expect(screen.getByText(ouverture.sujet)).toBeVisible();
  expect(screen.getByRole('button', { name: 'Arrêter le débat' })).toBeVisible();
  rerender(direct(26));
  const journal = screen.getByRole('log');
  const saisie = screen.getByRole('textbox');
  fireEvent.change(saisie, { target: { value: 'Le samedi matin ?' } });
  saisie.focus();
  rerender(direct(26, 'Reconnexion au débat…'));
  expect(screen.getByText('Reconnexion au débat…')).toBeVisible();
  expect(saisie).toHaveFocus();
  expect(saisie).toHaveValue('Le samedi matin ?');
  rerender(direct(40));
  expect(screen.queryByText('Reconnexion au débat…')).toBeNull();
  expect(screen.getByRole('log')).toBe(journal);
  fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));
  expect(intervenir).toHaveBeenCalledWith('Le samedi matin ?');
  fireEvent.click(screen.getByRole('button', { name: 'Continuer en arrière-plan' }));
  expect(masquer).toHaveBeenCalledOnce();
  fireEvent.click(screen.getByRole('button', { name: 'Arrêter le débat' }));
  expect(arreter).toHaveBeenCalledOnce();
});

it('relit la synthèse, la fin et le même fil une seule fois après le dernier tour', () => {
  const { rerender } = render(direct(67));
  const journal = screen.getByRole('log');
  const premier = within(journal).getAllByRole('article')[0];
  rerender(direct(fil.length));
  expect(screen.getByRole('log')).toBe(journal);
  expect(within(journal).getAllByRole('article')[0]).toBe(premier);
  expect(journal).toHaveTextContent('Le Stratège a manqué');
  expect(screen.getByTestId('board-synthesis')).toHaveTextContent('Consensus moyen');
  expect(screen.getByText('Date unique ou rendez-vous régulier ?')).toBeVisible();
  expect(screen.queryByRole('textbox')).toBeNull();
  expect(screen.getByRole('button', { name: 'Exporter en Markdown' })).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'Nouvelle question' }));
  expect(reposer).toHaveBeenCalledOnce();
});

it('rend le focus à la place qui a ouvert la fiche même si son état a changé', () => {
  const { rerender } = render(direct(26));
  const place = screen.getByRole('button', { name: /Analyste.*[Mm]ain levée/ });
  place.focus();
  fireEvent.click(place);
  const fermer = screen.getByRole('button', { name: 'Fermer la fiche' });
  fermer.focus();
  rerender(direct(40));
  expect(fermer).toHaveFocus();
  fireEvent.click(fermer);
  expect(place).toHaveFocus();
});
