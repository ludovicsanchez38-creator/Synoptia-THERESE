import { act, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { CommonToolConfirmationLayer } from './CommonToolConfirmationLayer';

describe('CommonToolConfirmationLayer', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('ne montre aucune carte sans action sensible en attente', () => {
    render(<CommonToolConfirmationLayer />);
    expect(screen.queryByTestId('tool-confirmation')).toBeNull();
  });

  it('garde la confirmation visible indépendamment du contenu principal', () => {
    useToolConfirmationStore.setState({
      pending: [
        {
          confirmation_id: 'common-shell', conversationId: 'fil-test',
          tool_name: 'send_email',
          arguments: {
            to: 'merci@example.fr',
            subject: 'Merci',
            body: 'Merci pour votre retour.',
          },
        },
      ],
    });

    render(
      <>
        <div data-testid="interface-content">Canevas actif</div>
        <CommonToolConfirmationLayer />
      </>,
    );

    expect(screen.getByText(/Confirmer l[’']envoi de l[’']email/)).toBeInTheDocument();
    expect(screen.getByText('merci@example.fr')).toBeInTheDocument();
  });

  it('réaffiche une confirmation uniquement dans sa conversation d’origine', () => {
    useChatStore.setState({ currentConversationId: 'bureau' });
    useToolConfirmationStore.getState().add({
      confirmation_id: 'projet-test',
      tool_name: 'create_project',
      arguments: { name: 'TEST' },
      conversationId: 'bureau',
    });

    render(<CommonToolConfirmationLayer />);
    expect(screen.getByText('Confirmer la création du projet')).toBeInTheDocument();

    act(() => useChatStore.setState({ currentConversationId: 'contact' }));
    expect(screen.queryByText('Confirmer la création du projet')).not.toBeInTheDocument();

    act(() => useChatStore.setState({ currentConversationId: 'bureau' }));
    expect(screen.getByText('Confirmer la création du projet')).toBeInTheDocument();
  });

  it('garde une carte pour chaque opération distincte, même si les arguments se ressemblent', () => {
    const add = useToolConfirmationStore.getState().add;
    for (const id of ['un', 'deux', 'un']) {
      add({
        confirmation_id: id,
        conversationId: 'fil-test',
        tool_name: 'create_project',
        arguments: { name: 'TEST' },
      });
    }
    render(<CommonToolConfirmationLayer />);
    expect(screen.getAllByText('Confirmer la création du projet')).toHaveLength(2);
  });
});
