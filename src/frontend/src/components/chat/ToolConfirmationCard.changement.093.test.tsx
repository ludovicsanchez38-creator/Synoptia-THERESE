/**
 * 0.93 : reporter, terminer, corriger ou supprimer depuis la conversation. La carte dit l'élément,
 * ce qu'il est aujourd'hui et ce qu'il devient ; aucun identifiant ne s'y lit.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { LISTES_A_RELIRE } from '../../lib/listesARelire';
import { confirmTool } from '../../services/api/chat';
import { useChatStore } from '../../stores/chatStore';
import { useContactsStore } from '../../stores/contactsStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

const REPORT = {
  geste: 'modifier', element: 'Rappel « Appeler l’assurance »', avant: 'jeudi 24 décembre à 9 h', apres: 'demain à 10 h',
  a_savoir: 'À ce moment, ton agenda a déjà : « Gaines ».', _cible: { quoi: 'rappel', id: 'c75536a8' }, _valeurs: { heure: '10:00' },
};

function poser(args: Record<string, unknown>) {
  useToolConfirmationStore.getState().add({ confirmation_id: 'm-1', conversationId: 'fil-test', tool_name: 'modifier_ou_annuler', arguments: args });
  return render(<ToolConfirmationCard />);
}

describe('la carte d’un changement', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('dit l’élément, avant et après, en français', () => {
    const { container } = poser(REPORT);
    const texte = container.textContent ?? '';
    expect(screen.getByText('Confirmer la modification')).toBeTruthy();
    expect(texte).toContain('Concerne : Rappel « Appeler l’assurance »');
    expect(texte).toContain('Avant : jeudi 24 décembre à 9 h');
    expect(texte).toContain('Après : demain à 10 h');
    expect(texte).toContain('« Gaines »');
    expect(texte).not.toMatch(/c75536a8|modifier|geste|_cible/);
  });

  it.each([['terminer', 'Confirmer que c’est terminé'], ['annuler', 'Confirmer la suppression']])('%s : « %s »', (geste, titre) => {
    poser({ ...REPORT, geste });
    expect(screen.getByText(titre)).toBeTruthy();
  });

  it('relit le carnet et les listes ouvertes après l’accord', async () => {
    const [relire, listes] = [vi.fn().mockResolvedValue(undefined), vi.fn()];
    window.addEventListener(LISTES_A_RELIRE, listes, { once: true });
    useContactsStore.setState({ fetchContacts: relire });
    vi.mocked(confirmTool).mockResolvedValue({ status: 'executed', result: 'Fiche mise à jour.' } as never);
    poser(REPORT);
    fireEvent.click(screen.getByRole('button', { name: /Confirmer/ }));
    await waitFor(() => expect(relire).toHaveBeenCalled());
    await waitFor(() => expect(listes).toHaveBeenCalledOnce());
  });
});

describe('le choix sur la série du lundi', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
    vi.mocked(confirmTool).mockResolvedValue({ status: 'executed', result: 'Décalé.' } as never);
  });

  const lundi = {
    geste: 'modifier', element: 'Réunion', avant: 'lundi à 9 h', apres: 'lundi à 11 h',
    _choix_serie: { ensemble: 'Toute la série, y compris les dates passées.' },
  };

  it.each([['Ce jour seulement', 'jour'], ['Toute la série', 'serie']])('%s, sans choix initial', async (nom, valeur) => {
    poser(lundi);
    const accord = screen.getByRole('button', { name: 'Confirmer' });
    expect(accord).toBeDisabled();
    expect(screen.getByText(/dates passées/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('radio', { name: new RegExp(nom) }));
    expect(confirmTool).not.toHaveBeenCalled();
    fireEvent.click(accord);
    await waitFor(() => expect(confirmTool).toHaveBeenCalledWith('m-1', true, {
      conversation_id: 'fil-test', portee_rendez_vous: valeur,
    }));
  });

  it('peut refuser sans choisir', async () => {
    poser(lundi);
    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    await waitFor(() => expect(confirmTool).toHaveBeenCalledWith('m-1', false, { conversation_id: 'fil-test' }));
  });
});

it('propose de remettre la tâche à faire sans choisir une série', () => {
  useChatStore.setState({ currentConversationId: 'fil-test' });
  useToolConfirmationStore.setState({ pending: [] });
  poser({ geste: 'rouvrir', element: 'Tâche « Appeler la scierie »', avant: 'terminée', apres: 'à faire' });
  expect(screen.getByText('Remettre la tâche à faire')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Confirmer' })).toBeEnabled();
  expect(screen.queryByRole('radio')).not.toBeInTheDocument();
});
