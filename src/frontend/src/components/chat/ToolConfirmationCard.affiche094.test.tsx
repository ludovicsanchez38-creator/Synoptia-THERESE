/** Sur une affiche déjà pleine, une demande de taille ne vaut pas une mesure. */
import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

function poser(format: string, avant?: string) {
  useChatStore.setState({ currentConversationId: 'vitrine' });
  useToolConfirmationStore.setState({ enCours: {}, pending: [{
    confirmation_id: 'panneau', tool_name: 'generate_document', conversationId: 'vitrine',
    arguments: { format, content: 'Fermeture de la galerie', _affiche: true, _titre_affiche_avant: avant },
  }] });
  render(<ToolConfirmationCard />);
}

it('garde le contenu et dit la taille précédente en attendant celle de la copie', () => {
  poser('docx', '43,5 pt');
  expect(screen.getByText('Fermeture de la galerie')).toBeInTheDocument();
  expect(screen.getByText(/Le titre mesure 43,5 pt.*après/)).toBeInTheDocument();
});

it('ne promet pas de changement sur une première affiche', () => {
  poser('docx');
  expect(screen.queryByText(/Le titre mesure/)).toBeNull();
});
