/**
 * 0.90.2 (décision de Ludo du 08/12/2026) : une nouvelle demande retire les
 * cartes plus anciennes. Avant, chaque demande gardait sa carte cliquable :
 * après avoir corrigé un destinataire, un clic sur l'ancienne carte envoyait
 * encore à la mauvaise personne. La carte retirée reste visible, dit pourquoi
 * et ne se confirme plus ; les cartes d'un même envoi restent confirmables.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { confirmTool } from '../../services/api/chat';
import { ApiError } from '../../services/api/core';
import { useChatStore } from '../../stores/chatStore';
import {
  CARTE_REMPLACEE,
  reprendreLesCartesDuFil,
  useToolConfirmationStore,
  type PendingConfirmation,
} from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

type Reponse = Awaited<ReturnType<typeof confirmTool>>;

function mail(id: string, fil: string, a: string, tour?: number): PendingConfirmation {
  return {
    confirmation_id: id, conversationId: fil, tool_name: 'send_email', tour,
    arguments: { to: [a], subject: 'Devis', body: 'Bonjour' },
  };
}

function cartes() {
  return useToolConfirmationStore.getState().pending.map((p) => [p.confirmation_id, Boolean(p.retiree)]);
}

describe('0.90.2 : une nouvelle demande retire les cartes plus anciennes', () => {
  let fil = '';

  beforeEach(() => {
    vi.mocked(confirmTool).mockReset();
    useChatStore.setState({ conversations: [], currentConversationId: null });
    useToolConfirmationStore.setState({ pending: [], enCours: {} });
    useChatStore.getState().createConversation();
    fil = useChatStore.getState().currentConversationId!;
  });

  it('la carte de l’envoi précédent est retirée, dit pourquoi et ne se confirme plus', () => {
    const { add } = useToolConfirmationStore.getState();
    add(mail('ancien', fil, 'mauvais@exemple.fr', 1));
    add(mail('corrige', fil, 'bon@exemple.fr', 2));
    expect(cartes()).toEqual([['ancien', true], ['corrige', false]]);

    render(<ToolConfirmationCard />);
    const retiree = screen.getByTestId('tool-confirmation-retiree');
    expect(retiree).toHaveTextContent(CARTE_REMPLACEE);
    expect(retiree).not.toHaveTextContent('mauvais@exemple.fr');
    // Un seul bouton d'envoi à l'écran : celui de la carte corrigée.
    expect(screen.getAllByRole('button', { name: /Envoyer/ })).toHaveLength(1);
    expect(screen.getByTestId('tool-confirmation')).toHaveTextContent('bon@exemple.fr');

    fireEvent.click(screen.getByRole('button', { name: /Fermer/ }));
    expect(cartes()).toEqual([['corrige', false]]);
    expect(confirmTool).not.toHaveBeenCalled();
  });

  it('présente les demandes en attente avant les avis de remplacement sans mélanger les actions', () => {
    const { add } = useToolConfirmationStore.getState();
    for (const [id, tour] of [['PROPULSER', 1], ['GENTIANE', 2], ['bilan.md', 3], ['notes.md', 3]] as const) {
      add({ confirmation_id: id, conversationId: fil, tool_name: 'atelier__search_files',
        arguments: { pattern: id }, tour });
    }
    render(<ToolConfirmationCard />);
    const boutons = screen.getAllByRole('button');
    expect(boutons.map(b => b.textContent)).toEqual([
      'Confirmer', 'Annuler', 'Confirmer', 'Annuler', 'Fermer', 'Fermer',
    ]);
    const demandes = screen.getAllByTestId('tool-confirmation');
    expect(demandes[0]).toHaveTextContent('bilan.md');
    expect(demandes[1]).toHaveTextContent('notes.md');
    expect(cartes()).toEqual([['PROPULSER', true], ['GENTIANE', true], ['bilan.md', false], ['notes.md', false]]);
    fireEvent.click(boutons[4]);
    expect(screen.getAllByRole('button', { name: 'Confirmer' })).toHaveLength(2);
    expect(screen.getByTestId('tool-confirmation-retiree')).toHaveTextContent(CARTE_REMPLACEE);
    expect(confirmTool).not.toHaveBeenCalled();
  });

  it('deux cartes nées du même envoi restent toutes deux confirmables', () => {
    const { add } = useToolConfirmationStore.getState();
    add({ confirmation_id: 'contact', conversationId: fil, tool_name: 'create_contact', tour: 3,
      arguments: { first_name: 'Léa' } });
    add({ confirmation_id: 'tache', conversationId: fil, tool_name: 'create_task', tour: 3,
      arguments: { title: 'Rappeler Léa' } });
    expect(cartes()).toEqual([['contact', false], ['tache', false]]);
    render(<ToolConfirmationCard />);
    expect(screen.queryByTestId('tool-confirmation-retiree')).toBeNull();
    expect(screen.getAllByTestId('tool-confirmation')).toHaveLength(2);
  });

  it('la suite rendue par un accord hérite de l’envoi de sa carte et ne retire pas sa sœur', async () => {
    const { add } = useToolConfirmationStore.getState();
    add({ confirmation_id: 'contact', conversationId: fil, tool_name: 'create_contact', tour: 5,
      arguments: { first_name: 'Léa' } });
    add(mail('soeur', fil, 'lea@exemple.fr', 5));
    vi.mocked(confirmTool).mockResolvedValue({
      status: 'executed', tool_name: 'create_contact', result: 'Contact créé.',
      confirmation: { confirmation_id: 'tache', tool_name: 'create_task', arguments: { title: 'Rappeler Léa' } },
    } as unknown as Reponse);
    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getAllByRole('button', { name: /Confirmer/ })[0]);
    await waitFor(() => expect(cartes()).toEqual([['soeur', false], ['tache', false]]));
    expect(useToolConfirmationStore.getState().pending.find((p) => p.confirmation_id === 'tache')?.tour).toBe(5);
  });

  it('une carte dont l’accord est déjà parti n’est pas marquée retirée', () => {
    const magasin = useToolConfirmationStore.getState();
    magasin.add(mail('parti', fil, 'a@exemple.fr', 1));
    magasin.marquerEnCours('parti', 'approve');
    useToolConfirmationStore.getState().add(mail('nouvelle', fil, 'b@exemple.fr', 2));
    expect(cartes()).toEqual([['parti', false], ['nouvelle', false]]);
  });

  it('les cartes d’une autre conversation ne sont jamais touchées', () => {
    const { add } = useToolConfirmationStore.getState();
    add(mail('autre', 'autre-fil', 'a@exemple.fr', 1));
    add(mail('ici', fil, 'b@exemple.fr', 2));
    expect(cartes()).toEqual([['autre', false], ['ici', false]]);
  });

  it('une carte reprise au rechargement (sans envoi connu) est retirée par la demande suivante, et la reprise ne retire rien', async () => {
    const { add } = useToolConfirmationStore.getState();
    add(mail('vivante', fil, 'a@exemple.fr', 7));
    await reprendreLesCartesDuFil(fil, async () => [{
      confirmation_id: 'reprise', tool_name: 'send_email', arguments: { to: ['c@exemple.fr'], subject: 's', body: 'b' },
    }]);
    expect(cartes()).toEqual([['vivante', false], ['reprise', false]]);
    useToolConfirmationStore.getState().add(mail('suivante', fil, 'd@exemple.fr', 8));
    expect(cartes()).toEqual([['vivante', true], ['reprise', true], ['suivante', false]]);
  });

  it('l’état retiré tient au changement de conversation', async () => {
    const { add } = useToolConfirmationStore.getState();
    add(mail('ancien', fil, 'mauvais@exemple.fr', 1));
    add(mail('corrige', fil, 'bon@exemple.fr', 2));
    render(<ToolConfirmationCard />);
    act(() => { useChatStore.getState().createConversation(); });
    await waitFor(() => expect(screen.queryByTestId('tool-confirmation-retiree')).toBeNull());
    act(() => { useChatStore.setState({ currentConversationId: fil }); });
    expect(await screen.findByTestId('tool-confirmation-retiree')).toHaveTextContent(CARTE_REMPLACEE);
    expect(screen.getAllByRole('button', { name: /Envoyer/ })).toHaveLength(1);
  });

  it('un accord refusé par le moteur (carte retirée ailleurs) retire la carte sans message d’erreur', async () => {
    useToolConfirmationStore.getState().add(mail('ancien', fil, 'mauvais@exemple.fr', 1));
    vi.mocked(confirmTool).mockRejectedValue(new ApiError(409, 'Conflict', CARTE_REMPLACEE));
    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getByRole('button', { name: /Envoyer/ }));
    expect(await screen.findByTestId('tool-confirmation-retiree')).toHaveTextContent(CARTE_REMPLACEE);
    expect(cartes()).toEqual([['ancien', true]]);
    expect(useChatStore.getState().conversations.find((c) => c.id === fil)?.messages ?? []).toEqual([]);
    expect(useToolConfirmationStore.getState().enCours).toEqual({});
  });

  describe('la carte retirée s’en va quand la nouvelle est tranchée (Hélène, défaut 1)', () => {
    it('confirmer la nouvelle carte fait partir l’ancienne, retirée', async () => {
      const { add } = useToolConfirmationStore.getState();
      add({ confirmation_id: 'vendredi', conversationId: fil, tool_name: 'create_task', tour: 1,
        arguments: { title: 'Envoyer le devis à Martin', due_date: '2026-12-11' } });
      add({ confirmation_id: 'lundi', conversationId: fil, tool_name: 'create_task', tour: 2,
        arguments: { title: 'Envoyer le devis à Martin', due_date: '2026-12-14' } });
      vi.mocked(confirmTool).mockResolvedValue({
        status: 'executed', tool_name: 'create_task', result: 'Tâche créée : Envoyer le devis à Martin.',
      } as unknown as Reponse);
      render(<ToolConfirmationCard />);
      fireEvent.click(screen.getByRole('button', { name: /Confirmer/ }));
      await waitFor(() => expect(cartes()).toEqual([]));
      expect(screen.queryByText(CARTE_REMPLACEE)).toBeNull();
      expect(screen.queryByTestId('tool-confirmation-retiree')).toBeNull();
    });

    it('refuser la nouvelle carte fait aussi partir l’ancienne', async () => {
      const { add } = useToolConfirmationStore.getState();
      add(mail('ancien', fil, 'mauvais@exemple.fr', 1));
      add(mail('corrige', fil, 'bon@exemple.fr', 2));
      vi.mocked(confirmTool).mockResolvedValue({ status: 'cancelled', tool_name: 'send_email' } as unknown as Reponse);
      render(<ToolConfirmationCard />);
      fireEvent.click(screen.getByRole('button', { name: /Annuler/ }));
      await waitFor(() => expect(cartes()).toEqual([]));
    });

    it('tant que la nouvelle attend, l’ancienne reste ; une carte sœur encore en attente ne la retient pas', async () => {
      const { add } = useToolConfirmationStore.getState();
      add(mail('ancien', fil, 'mauvais@exemple.fr', 1));
      add(mail('b', fil, 'b@exemple.fr', 2));
      add({ confirmation_id: 'c', conversationId: fil, tool_name: 'create_task', tour: 2,
        arguments: { title: 'Rappeler' } });
      expect(cartes()).toEqual([['ancien', true], ['b', false], ['c', false]]);
      vi.mocked(confirmTool).mockResolvedValue({ status: 'executed', tool_name: 'send_email', result: 'Email envoyé.' } as unknown as Reponse);
      render(<ToolConfirmationCard />);
      fireEvent.click(screen.getByRole('button', { name: /Envoyer/ }));
      // « b » l'a remplacée et vient d'être tranchée : l'ancienne part, « c » attend encore.
      await waitFor(() => expect(cartes()).toEqual([['c', false]]));
    });

    it('plus aucune carte à confirmer dans le fil : les retirées partent, celles d’un autre fil restent', () => {
      const magasin = useToolConfirmationStore.getState();
      magasin.add(mail('a1', fil, 'a@exemple.fr', 1));
      magasin.add(mail('a2', fil, 'b@exemple.fr', 2));
      magasin.add(mail('x1', 'autre-fil', 'c@exemple.fr', 1));
      magasin.add(mail('x2', 'autre-fil', 'd@exemple.fr', 2));
      // La carte qui a remplacé « a1 » disparaît sans être tranchée ici
      // (remplacée à son tour par une carte de dossier, par exemple) : il ne
      // reste rien à confirmer dans le fil, la retirée s'en va aussi.
      useToolConfirmationStore.getState().remove('a2');
      expect(cartes()).toEqual([['x1', true], ['x2', false]]);
    });

    it('fermer à la main reste possible pendant que la nouvelle attend', () => {
      const { add } = useToolConfirmationStore.getState();
      add(mail('ancien', fil, 'mauvais@exemple.fr', 1));
      add(mail('corrige', fil, 'bon@exemple.fr', 2));
      render(<ToolConfirmationCard />);
      fireEvent.click(screen.getByRole('button', { name: /Fermer/ }));
      expect(cartes()).toEqual([['corrige', false]]);
    });
  });
});
