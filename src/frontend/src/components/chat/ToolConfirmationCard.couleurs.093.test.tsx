/** 0.93 (décision de Ludo du 22/12) : « mets tout en vert » garde le fichier, et la carte montre ce qui change. */
import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

const poser = (ecran: Record<string, unknown>) => {
  useChatStore.setState({ currentConversationId: 'fil' });
  useToolConfirmationStore.setState({ enCours: {}, pending: [{
    confirmation_id: 'k', tool_name: 'generate_document', conversationId: 'fil',
    arguments: { format: 'docx', content: 'Texte', _retouche_ecran: { nom: 'contrat.docx', changements: [], ajouts: [], retires: [], ...ecran } },
  }] });
  render(<ToolConfirmationCard />);
};

it('les couleurs avant et après, puis ce qui garde la sienne', () => {
  poser({ bilan: 'ses couleurs passées en vert', couleurs: [['4472C4', '2E7D4F'], ['D9E2F3', 'CEE8D8']], gardees: ['Les images et les logos gardent leurs couleurs.'] });
  expect(screen.getByText(/« contrat\.docx » est repris dans une copie, avec ses couleurs passées en vert/)).toBeInTheDocument();
  const paires = screen.getAllByTestId('couleur-changee');
  expect(paires).toHaveLength(2);
  expect(paires[0].querySelectorAll('span')[1]).toHaveStyle({ backgroundColor: '#2E7D4F' });
  expect(screen.getByText(/gardent leurs couleurs/)).toBeInTheDocument();
});

it('une valeur qui n’est pas une couleur ne passe pas dans le style', () => {
  poser({ bilan: 'ses couleurs passées en vert', couleurs: [['4472C4', 'red;background:url(x)']] });
  expect(screen.queryByTestId('couleur-changee')).toBeNull();
});

it('une retouche de texte s’affiche comme avant', () => {
  poser({ bilan: '1 passage modifié', changements: [['200 €', '300 €']] });
  expect(screen.queryByTestId('couleur-changee')).toBeNull();
  expect(screen.getByText('« 300 € »')).toBeInTheDocument();
});
