/**
 * THÉRÈSE 0.90, lot 2 : la barre de gauche.
 *
 * Ajout de Ludo (05/12, TG 24364) : épingler une conversation, la renommer et
 * la supprimer depuis la barre. Corrections des personas : date et titre
 * complet au survol, un nom sur chaque icône. Le repli est une préférence.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../../services/api/chat', async (original) => ({
  ...(await original<typeof import('../../services/api/chat')>()),
  epinglerConversation: vi.fn(async (_id: string, epinglee: boolean) => ({ pinned_at: epinglee ? '2026-12-05T13:00:00Z' : null })),
  renameConversation: vi.fn(async () => ({})),
  deleteConversation: vi.fn(async () => undefined),
  exportConversation: vi.fn(async () => undefined),
}));

import * as api from '../../services/api/chat';
import { useChatStore, type Conversation } from '../../stores/chatStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { _clearEscapeHandlers, runTopEscapeHandler } from '../../lib/escapeStack';
import { trierLesFils } from '../../lib/filsDeLaBarre';
import { BarreLaterale, type BasDeBarre } from './BarreLaterale';

function fil(id: string, title: string, updatedAt: string, extra: Partial<Conversation> = {}): Conversation {
  return { id, title, messages: [], createdAt: new Date(updatedAt), updatedAt: new Date(updatedAt), synced: true, ...extra } as Conversation;
}

const bas: BasDeBarre = {
  onControleDesDonnees: vi.fn(), controleOuvert: false, onParametres: vi.fn(), onProfil: vi.fn(),
  etatDuProfil: 'loaded', nomAffiche: 'Ludo', espace: 'Synoptïa',
};

function monter(repliee = false, onBasculer = vi.fn()) {
  return render(
    <BarreLaterale
      repliee={repliee}
      onBasculer={onBasculer}
      entreesDuHaut={[{ entree: 'home.open', libelle: 'Accueil', icone: null, onClick: vi.fn() }]}
      rubriques={[{ entree: 'projects', libelle: 'Projets', icone: null, onClick: vi.fn() }]}
      outils={[{ entree: 'legal', libelle: 'Juridique', icone: null, onClick: vi.fn() }]}
      onOuvrirConversation={vi.fn()}
      conversationOuverte={false}
      onToutesLesConversations={vi.fn()}
      bas={bas}
    />,
  );
}

const fils = () => within(screen.getByRole('list', { name: 'Récents' }));

describe('Barre de gauche : les fils récents', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    _clearEscapeHandlers();
    useChatStore.setState({
      conversations: [
        fil('a', 'Devis Orion', '2026-12-05T10:00:00Z'),
        fil('b', 'Relance Odile', '2026-12-04T10:00:00Z', { pinnedAt: '2026-12-01T09:00:00Z' }),
        fil('c', 'Brouillon jetable', '2026-12-05T11:00:00Z', { ephemeral: true }),
      ],
      currentConversationId: null,
    });
  });

  it('épinglées d’abord, puis du plus récent au plus ancien ; les éphémères n’y sont pas', () => {
    const ordre = trierLesFils(useChatStore.getState().conversations).map((c) => c.id);
    expect(ordre).toEqual(['b', 'a']);
  });

  it('chaque fil montre sa date et donne son titre complet au survol', () => {
    monter();
    const lignes = fils().getAllByTestId('barre-fil');
    expect(lignes).toHaveLength(2);
    expect(lignes[0]).toHaveTextContent('Relance Odile');
    expect(lignes[0].getAttribute('title')).toMatch(/^Relance Odile · /);
    expect(within(lignes[0]).getByLabelText('Épinglée')).toBeInTheDocument();
  });

  it('épingler passe par le moteur et remonte le fil en tête', async () => {
    monter();
    fireEvent.click(screen.getByRole('button', { name: 'Actions pour Devis Orion' }));
    await act(async () => { fireEvent.click(screen.getByRole('menuitem', { name: 'Épingler' })); });
    expect(api.epinglerConversation).toHaveBeenCalledWith('a', true);
    await waitFor(() => expect(fils().getAllByTestId('barre-fil')[0]).toHaveTextContent('Devis Orion'));
  });

  it('un échec de l’épinglage rend l’état précédent et le dit', async () => {
    vi.mocked(api.epinglerConversation).mockRejectedValueOnce(new Error('hors ligne'));
    monter();
    fireEvent.click(screen.getByRole('button', { name: 'Actions pour Relance Odile' }));
    await act(async () => { fireEvent.click(screen.getByRole('menuitem', { name: 'Désépingler' })); });
    expect(useChatStore.getState().conversations.find((c) => c.id === 'b')?.pinnedAt).toBe('2026-12-01T09:00:00Z');
    expect(screen.getByRole('alert')).toHaveTextContent('n’a pas pu être désépinglée');
  });

  it('renommer depuis la barre', async () => {
    monter();
    fireEvent.click(screen.getByRole('button', { name: 'Actions pour Devis Orion' }));
    fireEvent.click(screen.getByRole('menuitem', { name: 'Renommer' }));
    const champ = screen.getByLabelText('Nouveau titre de la conversation');
    fireEvent.change(champ, { target: { value: 'Devis Orion v2' } });
    await act(async () => { fireEvent.keyDown(champ, { key: 'Enter' }); });
    expect(api.renameConversation).toHaveBeenCalledWith('a', 'Devis Orion v2');
    expect(useChatStore.getState().conversations.find((c) => c.id === 'a')?.title).toBe('Devis Orion v2');
  });

  it('supprimer demande une confirmation, puis retire le fil', async () => {
    monter();
    fireEvent.click(screen.getByRole('button', { name: 'Actions pour Devis Orion' }));
    fireEvent.click(screen.getByRole('menuitem', { name: 'Supprimer' }));
    expect(api.deleteConversation).not.toHaveBeenCalled();
    const confirmation = screen.getByRole('group', { name: 'Supprimer Devis Orion' });
    await act(async () => { fireEvent.click(within(confirmation).getByRole('button', { name: 'Supprimer' })); });
    expect(api.deleteConversation).toHaveBeenCalledWith('a');
    expect(useChatStore.getState().conversations.some((c) => c.id === 'a')).toBe(false);
  });

  it('Échap ferme le menu d’abord', () => {
    monter();
    fireEvent.click(screen.getByRole('button', { name: 'Actions pour Devis Orion' }));
    expect(screen.getByRole('menu')).toBeInTheDocument();
    act(() => { runTopEscapeHandler(); });
    expect(screen.queryByRole('menu')).toBeNull();
  });
});

describe('Barre de gauche : repliée', () => {
  beforeEach(() => {
    _clearEscapeHandlers();
    useChatStore.setState({ conversations: [], currentConversationId: null });
  });

  it('chaque icône garde un nom et une infobulle', () => {
    monter(true);
    const barre = screen.getByTestId('barre-laterale');
    const sansNom = Array.from(barre.querySelectorAll('button')).filter(
      (b) => !(b.getAttribute('aria-label') || b.textContent?.trim()),
    );
    expect(sansNom).toEqual([]);
    expect(screen.getByRole('button', { name: 'Accueil' })).toHaveAttribute('title', 'Accueil');
    expect(screen.getByRole('button', { name: 'Contrôle des données' })).toHaveAttribute('title', 'Contrôle des données');
  });

  it('les Outils s’ouvrent à côté de l’icône, Échap les referme', () => {
    monter(true);
    fireEvent.click(screen.getByRole('button', { name: 'Outils' }));
    expect(screen.getByRole('group', { name: 'Outils' })).toBeInTheDocument();
    act(() => { runTopEscapeHandler(); });
    expect(screen.queryByRole('group', { name: 'Outils' })).toBeNull();
  });

  it('le repli est une préférence rangée avec les autres, pas une clé à part', () => {
    usePersonalisationStore.getState().setBarreRepliee(true);
    expect(usePersonalisationStore.getState().barreRepliee).toBe(true);
    const persiste = usePersonalisationStore.persist.getOptions().partialize?.(usePersonalisationStore.getState()) as Record<string, unknown>;
    expect(persiste.barreRepliee).toBe(true);
    usePersonalisationStore.getState().setBarreRepliee(false);
  });
});
