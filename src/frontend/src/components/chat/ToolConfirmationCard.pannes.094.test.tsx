/**
 * 0.94 (relecture des pannes, 28/12/2026) : la personne dit oui au moment où
 * tout casse. Avant, « Erreur lors de l'action : Impossible de contacter le
 * serveur » ne disait pas si le mail était parti, et la carte s'effaçait de
 * l'écran même quand le moteur la gardait.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { MOTEUR_MUET, REPONSE_PERDUE, RIEN_FAIT } from '../../lib/echecDeCarte';
import { lireLesCartesEnAttente } from '../../services/api/cartesEnAttente';
import { confirmTool } from '../../services/api/chat';
import { ApiError } from '../../services/api/core';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));
vi.mock('../../services/api/cartesEnAttente', () => ({ lireLesCartesEnAttente: vi.fn() }));

const COUPURE = new ApiError(0, 'NetworkError', 'Impossible de contacter le serveur');
const DISQUE_PLEIN = 'Rien n’a été fait, la carte t’attend. Ton disque est plein. Libère de la place, puis accepte-la de nouveau.';
const PERDUE = 'Cette carte n’est plus disponible, et rien n’a été fait : refais ta demande si tu en as encore besoin.';

describe('la carte acceptée au moment où tout casse', () => {
  let fil = '';
  const enAttente = () => useToolConfirmationStore.getState().pending.map((p) => p.confirmation_id);
  const lus = () => useChatStore.getState().conversations.find((c) => c.id === fil)?.messages.map((m) => m.content) ?? [];
  const carte = () => ({ confirmation_id: 'mail-1', tool_name: 'send_email', arguments: { to: 'zoe@exemple.test', subject: 'Devis', body: 'Bonjour' } });

  beforeEach(() => {
    vi.mocked(confirmTool).mockReset();
    vi.mocked(lireLesCartesEnAttente).mockReset();
    useChatStore.setState({ conversations: [], currentConversationId: null });
    useToolConfirmationStore.setState({ pending: [], enCours: {} });
    useChatStore.getState().createConversation();
    fil = useChatStore.getState().currentConversationId!;
    useToolConfirmationStore.getState().add({ ...carte(), conversationId: fil });
  });

  async function envoyer(erreur: unknown) {
    vi.mocked(confirmTool).mockRejectedValueOnce(erreur);
    render(<ToolConfirmationCard />);
    fireEvent.click(screen.getByRole('button', { name: /Envoyer/ }));
    await waitFor(() => expect(lus()).toHaveLength(1));
  }

  it('le moteur ne répond plus : le doute se dit, la carte reste', async () => {
    vi.mocked(lireLesCartesEnAttente).mockRejectedValue(COUPURE);
    await envoyer(COUPURE);
    expect(lus()).toEqual([MOTEUR_MUET]);
    expect(enAttente()).toEqual(['mail-1']);
    await waitFor(() => expect(screen.getByRole('button', { name: /Envoyer/ })).toBeEnabled());
  });

  it('le moteur répond de nouveau et garde la carte : rien n’est fait, elle s’accepte de nouveau', async () => {
    vi.mocked(lireLesCartesEnAttente).mockResolvedValue([carte()]);
    await envoyer(COUPURE);
    expect(lus()).toEqual([RIEN_FAIT]);
    vi.mocked(confirmTool).mockResolvedValueOnce({ status: 'executed', tool_name: 'send_email', result: 'E-mail envoyé à zoe@exemple.test' });
    await waitFor(() => expect(screen.getByRole('button', { name: /Envoyer/ })).toBeEnabled());
    fireEvent.click(screen.getByRole('button', { name: /Envoyer/ }));
    await waitFor(() => expect(lus().at(-1)).toContain('E-mail envoyé'));
    expect(enAttente()).toEqual([]);
  });

  it.each([
    ['coupure', COUPURE],
    ['erreur interne', new ApiError(500, 'Internal Server Error', 'Une erreur inattendue s’est produite, réessaie.')],
  ])('%s, et la carte n’attend plus : jamais « réessaie »', async (_nom, erreur) => {
    vi.mocked(lireLesCartesEnAttente).mockResolvedValue([]);
    await envoyer(erreur);
    expect(lus()).toEqual([REPONSE_PERDUE]);
    await waitFor(() => expect(enAttente()).toEqual([]));
  });

  it('disque plein : la phrase du moteur passe telle quelle, la carte attend', async () => {
    vi.mocked(lireLesCartesEnAttente).mockResolvedValue([carte()]);
    await envoyer(new ApiError(503, 'Service Unavailable', DISQUE_PLEIN));
    expect(lus()).toEqual([DISQUE_PLEIN]);
    expect(enAttente()).toEqual(['mail-1']);
  });

  it('moteur relancé, carte perdue : rien n’est fait et elle s’en va', async () => {
    vi.mocked(lireLesCartesEnAttente).mockResolvedValue([]);
    await envoyer(new ApiError(404, 'Not Found', PERDUE));
    expect(lus()).toEqual([PERDUE]);
    await waitFor(() => expect(enAttente()).toEqual([]));
  });
});
