/** 0.94 : ce que la personne n'a pas donné elle-même se lit en tête de la carte, avant son accord. */
import { render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ToolConfirmationCard } from './ToolConfirmationCard';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { useChatStore } from '../../stores/chatStore';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

const ADRESSE = 'Tu n’as pas écrit compta@ailleurs.test dans cette conversation, et ton carnet ne l’a pas. Vérifie cette adresse avant d’accepter.';
const COMPTE = 'Tu n’as pas écrit ce compte bancaire dans cette conversation, et ce n’est pas celui de ton profil : FR76 3000 6000 0112 3456 7890 189.';

function afficher(tool_name: string, args: Record<string, unknown>) {
  useToolConfirmationStore.getState().add({ confirmation_id: 'c1', conversationId: 'fil', tool_name, arguments: args });
  render(<ToolConfirmationCard />);
}

describe('Le cadre « À vérifier »', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil' });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('se lit avant le détail du mail, et le bouton Envoyer le cite', () => {
    afficher('send_email', { to: 'zoe@client.test', cc: 'compta@ailleurs.test', subject: 'Re: Jeudi', body: 'Bonjour Zoé', _a_verifier: [ADRESSE, COMPTE] });
    const cadre = screen.getByTestId('a-verifier');
    expect(within(cadre).getByText('À vérifier')).toBeVisible();
    expect(within(cadre).getByText(ADRESSE)).toBeVisible();
    expect(within(cadre).getByText(COMPTE)).toBeVisible();
    expect(cadre.compareDocumentPosition(screen.getByText('Bonjour Zoé')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Envoyer' })).toHaveAccessibleDescription(expect.stringContaining('compta@ailleurs.test'));
  });

  it.each([
    ['create_calendar_event', { summary: 'Zoé', start: '2027-01-14T09:00:00Z', end: '2027-01-14T10:00:00Z' }],
    ['modifier_ou_annuler', { geste: 'modifier', element: 'Fiche de Zoé', avant: 'a', apres: 'b' }],
    ['generate_document', { format: 'docx', title: 'Lettre', content: 'Madame' }],
    ['create_contact', { first_name: 'Hugo', last_name: 'Vial' }],
    ['a1b2__post_message', { channel: 'public', text: 'Bonjour' }],
  ])('se lit aussi sur la carte %s', (outil, args) => {
    afficher(outil, { ...args, _a_verifier: [COMPTE] });
    expect(screen.getByTestId('a-verifier')).toHaveTextContent(COMPTE);
  });

  it('ne prend aucune place quand il n’y a rien à dire', () => {
    afficher('send_email', { to: 'zoe@client.test', subject: 'Jeudi', body: 'Bonjour', _a_verifier: [] });
    expect(screen.queryByTestId('a-verifier')).toBeNull();
    expect(screen.getByRole('button', { name: 'Envoyer' })).not.toHaveAttribute('aria-describedby');
  });
});
