/**
 * THÉRÈSE 0.90, réponses de Ludo du 05/12 (15h53) :
 * - Q10 : les rubriques (Projets à Connecteurs) sont repliées par défaut,
 *   comme Outils, pour alléger le premier écran ;
 * - Q2 : les quatre connexions (agenda, Outlook, Gmail, Odoo) quittent les
 *   Outils pour Connecteurs ; les Outils gardent onze entrées, plus « Tout le
 *   catalogue » en bas (Q1).
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { CAPACITES_DES_CONNECTEURS, CAPACITES_DES_OUTILS } from '../../lib/pointsDEntree';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { deplierLesConnecteurs, deplierLesOutils, deplierLesRubriques } from '../../test/barreDeLaCoque';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

const RUBRIQUES = ['Projets', 'Tâches', 'Devis et factures', 'Documents', 'Mémoire', 'Compétences', 'Connecteurs'];
const CONNEXIONS = ['Brancher un agenda', 'Connecter Outlook', 'Connecter Gmail', 'Connecter Odoo'];

const barre = () => within(screen.getByRole('navigation', { name: 'Navigation principale' }));
const groupe = (id: string) => document.querySelector<HTMLButtonElement>(`[data-entree="groupe:${id}"]`);

beforeEach(() => {
  _clearEscapeHandlers();
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useNavigationStore.setState(useNavigationStore.getInitialState());
  usePersonalisationStore.setState({ modulesMasques: [], barreRepliee: false, skipDashboard: false });
});

describe('Q10 : les rubriques repliées par défaut', () => {
  it('au premier écran, Rubriques et Outils sont deux groupes fermés ; aucune rubrique n’est à l’écran', () => {
    render(<ConversationCanvasPrototype />);
    expect(groupe('rubriques')).toHaveAttribute('aria-expanded', 'false');
    expect(groupe('outils')).toHaveAttribute('aria-expanded', 'false');
    for (const nom of RUBRIQUES) expect(barre().queryByRole('button', { name: nom })).toBeNull();
  });

  it('dépliées, elles montrent les sept rubriques dans l’ordre', () => {
    render(<ConversationCanvasPrototype />);
    deplierLesRubriques();
    const liste = within(screen.getByRole('group', { name: 'Rubriques' }));
    const noms = liste.getAllByRole('button').map((b) => b.getAttribute('aria-label') ?? b.textContent?.trim());
    expect(noms).toEqual(RUBRIQUES);
  });

  it('refermées, elles signalent la page ouverte : le groupe s’allume', async () => {
    render(<ConversationCanvasPrototype />);
    deplierLesRubriques();
    await act(async () => { fireEvent.click(barre().getByRole('button', { name: 'Projets' })); });
    fireEvent.click(groupe('rubriques') as HTMLElement);
    expect(groupe('rubriques')).toHaveAttribute('aria-expanded', 'false');
    expect(groupe('rubriques')?.className).toMatch(/\btext-accent\b/);
  });
});

describe('Q2 : les connexions vivent sous Connecteurs', () => {
  it('Connecteurs est un groupe : sa page d’abord, puis les quatre connexions', () => {
    render(<ConversationCanvasPrototype />);
    deplierLesConnecteurs();
    const connecteurs = within(screen.getByRole('group', { name: 'Connecteurs' }));
    expect(connecteurs.getAllByRole('button').map((b) => b.getAttribute('aria-label'))).toEqual([
      'Vue d’ensemble', ...CONNEXIONS,
    ]);
  });

  it('les Outils gardent onze entrées et « Tout le catalogue », sans aucune connexion', () => {
    render(<ConversationCanvasPrototype />);
    deplierLesOutils();
    const outils = within(screen.getByRole('group', { name: 'Outils' }));
    const noms = outils.getAllByRole('button').map((b) => b.getAttribute('aria-label'));
    expect(noms).toHaveLength(12);
    expect(noms[11]).toBe('Tout le catalogue');
    for (const connexion of CONNEXIONS) expect(noms).not.toContain(connexion);
    expect(CAPACITES_DES_OUTILS).toHaveLength(11);
    expect(CAPACITES_DES_CONNECTEURS).toHaveLength(4);
  });

  it('barre repliée : les rubriques s’ouvrent à côté, Connecteurs déplié sous son nom', () => {
    usePersonalisationStore.setState({ barreRepliee: true });
    render(<ConversationCanvasPrototype />);
    fireEvent.click(groupe('rubriques') as HTMLElement);
    const flottant = within(screen.getByRole('group', { name: 'Rubriques' }));
    const connecteurs = within(flottant.getByRole('group', { name: 'Connecteurs' }));
    expect(connecteurs.getAllByRole('button')).toHaveLength(5);
  });
});
