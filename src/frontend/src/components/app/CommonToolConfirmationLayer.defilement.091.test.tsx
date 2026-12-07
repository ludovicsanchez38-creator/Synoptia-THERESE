/**
 * 0.91, point 17 duodecies (cartes empilées, campagne de testeurs du 06/12) :
 * six cartes de recherche dépassaient la fenêtre, sans barre de défilement.
 * La pile est bornée en hauteur et défile ; le fil réserve la hauteur bornée.
 */
import { act, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { CommonToolConfirmationLayer } from './CommonToolConfirmationLayer';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

describe('0.91 : la pile de cartes défile au lieu de sortir de la fenêtre', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [], hauteurCalque: 0 });
  });

  it('le bloc des cartes a une hauteur maximale et défile', () => {
    render(<CommonToolConfirmationLayer />);
    act(() => {
      for (let i = 0; i < 6; i += 1) {
        useToolConfirmationStore.getState().add({
          confirmation_id: `c-${i}`, conversationId: 'fil-test',
          tool_name: 'create_task', arguments: { title: `Tâche ${i}` },
        });
      }
    });
    const cartes = screen.getAllByTestId('tool-confirmation');
    expect(cartes).toHaveLength(6);
    const bloc = screen.getByTestId('pile-de-cartes');
    expect(bloc.className).toMatch(/\boverflow-y-auto\b/);
    expect(bloc.className).toMatch(/\bmax-h-\[/);
    expect(bloc.contains(cartes[0])).toBe(true);
  });
});
