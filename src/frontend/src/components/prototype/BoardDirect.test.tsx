import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { BoardWorkspaceCanvas } from './BoardConversationCard';
import * as apiBoard from '../../services/api/board';
import { fil, ouverture } from './exempleDebat.testUtils';
import type { BoardRunState } from './usePrototypeBoardData';

const intervenir = vi.fn().mockResolvedValue(undefined);
const arreter = vi.fn().mockResolvedValue(undefined);
const masquer = vi.fn();
const reposer = vi.fn();

function direct(nombre: number, erreur: string | null = null, evenements = fil) {
  const run: BoardRunState = {
    status: nombre === fil.length ? 'complete' : 'running', question: ouverture.sujet, context: 'Huit places',
    mode: 'cloud', phase: 'Débat en cours', advisors: {}, isSearchingWeb: false, error: erreur,
    decisionId: ouverture.debat_id, synthesis: null, debat: { fil: evenements.slice(0, nombre), intervenir, arreter },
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

it('réunit les sept places et leurs fiches dans la salle, y compris en repli', () => {
  const { rerender } = render(direct(26));
  const places = screen.getByRole('list', { name: 'Participants' });
  expect(within(places).getAllByRole('button')).toHaveLength(7);
  const analyste = within(places).getByRole('button', { name: /Analyste.*OpenAI.*Main levée.*fréquentation/ });
  fireEvent.click(analyste);
  const fiche = screen.getByRole('region', { name: /Analyste/ });
  expect(analyste).toHaveAttribute('aria-controls', fiche.id);
  expect(fiche).toHaveTextContent('0.0050 $');
  fireEvent.click(screen.getByRole('button', { name: /Replier la salle|Voir la salle/ }));
  expect(within(places).getAllByRole('button')).toHaveLength(7);
  rerender(direct(39));
  fireEvent.click(within(places).getByRole('button', { name: 'Vous avez la parole' }));
  expect(screen.getByRole('region', { name: 'Vous' })).toHaveTextContent('Tes interventions');
  rerender(direct(62));
  expect(within(places).getByRole('button', { name: /Stratège.*Absent/ })).toBeVisible();
});

function observerDefilement() {
  const deplacements: Element[] = [];
  const zone = screen.getByRole('region', { name: 'Fil du débat' });
  zone.querySelectorAll('*').forEach(element => {
    element.scrollIntoView = () => deplacements.push(element);
  });
  return { zone, deplacements };
}

it.each([true, false])('garde la conclusion à portée quand le fil change de hauteur à la clôture (synthèse %s)', disponible => {
  const cloture = fil.at(-2);
  if (cloture?.type !== 'parole') throw new Error('Dernière réplique absente');
  const evenements = fil.map(e => e === cloture ? { ...cloture, synthese_disponible: disponible } : e);
  const { rerender } = render(direct(fil.length - 1, null, evenements));
  const dernier = within(screen.getByRole('log')).getAllByRole('article').at(-1)!;
  const cible = disponible ? screen.getByTestId('board-synthesis') : dernier;
  const { deplacements } = observerDefilement();
  rerender(direct(fil.length, null, evenements));
  expect(deplacements).toHaveLength(1);
  expect(deplacements[0].contains(cible)).toBe(true);
  expect(cible).not.toHaveFocus();
});

it('ne déplace pas le fil à la clôture si le dirigeant relit un avis', () => {
  const { rerender } = render(direct(fil.length - 1));
  const { zone, deplacements } = observerDefilement();
  Object.defineProperty(zone, 'scrollHeight', { value: 1000 });
  fireEvent.scroll(zone, { target: { scrollTop: 200 } });
  rerender(direct(fil.length));
  expect(deplacements).toHaveLength(0);
  expect(zone.scrollTop).toBe(200);
});

it('laisse exporter les échanges en cours sans attendre la clôture ni masquer l’arrêt', () => {
  const { rerender } = render(direct(26));
  const exporter = () => screen.getByRole('button', { name: 'Exporter en Markdown' });
  const bouton = exporter();
  expect(bouton).toBeEnabled();
  expect(screen.getByRole('button', { name: 'Arrêter le débat' })).toBeVisible();
  expect(screen.getByRole('textbox', { name: 'Intervenir dans le débat' })).toBeVisible();
  bouton.focus();
  rerender(direct(54));
  expect(exporter()).toHaveFocus();
  rerender(direct(fil.length));
  expect(exporter()).toBe(bouton);
  expect(exporter()).toHaveFocus();
});

it('garde le bouton dans le parcours clavier et évite le double export en cours', async () => {
  let terminer!: () => void;
  const exportation = vi.spyOn(apiBoard, 'exporterDebat').mockImplementation(() =>
    new Promise(resolve => { terminer = () => resolve('browser_download_started'); }));
  try {
    render(direct(26));
    const bouton = screen.getByRole('button', { name: 'Exporter en Markdown' });
    bouton.focus();
    fireEvent.click(bouton);
    expect(bouton).toHaveAttribute('aria-disabled', 'true');
    expect(bouton).toBeEnabled();
    fireEvent.click(bouton);
    expect(exportation).toHaveBeenCalledOnce();
    expect(exportation).toHaveBeenCalledWith(ouverture.debat_id);
    await act(async () => terminer());
    expect(bouton).toHaveFocus();
    expect(bouton).toHaveAttribute('aria-disabled', 'false');
    expect(screen.getByText('Export lancé.')).toBeVisible();
  } finally {
    exportation.mockRestore();
  }
});
