/**
 * B-1454 (recette P-146, lot 3) : la carte qui précède la création d'un
 * document s'intitulait « Confirmer l'action generate_document », le nom
 * technique de l'outil, et listait les clés brutes (format, content).
 */
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

describe('B-1454 : la création d’un document se confirme en français', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('titre et détails lisibles, sans nom d’outil', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'doc-1', conversationId: 'fil-test',
      tool_name: 'generate_document',
      arguments: { format: 'pptx', content: "## Offre d'accompagnement\n- Agenda partagé" },
    });
    render(<ToolConfirmationCard />);
    expect(screen.getByText('Confirmer la création du document')).toBeInTheDocument();
    expect(screen.getByText('Présentation PowerPoint (.pptx)')).toBeInTheDocument();
    expect(screen.queryByText(/generate_document/)).toBeNull();
    expect(screen.queryByText('content')).toBeNull();
  });

  it('montre les destinations de la page avant écriture sans liens cliquables', () => {
    const adresse = 'https://exemple.test/bilan?q=2&ligne=3#total';
    const page = 'notes/bilan.md';
    useToolConfirmationStore.getState().add({
      confirmation_id: 'page', conversationId: 'fil-test',
      tool_name: 'fichiers__write_file',
      arguments: {
        path: '/projet/' + page, _chemin_page_projet: page,
        content: `[Source](${adresse}) et [Source](../autre.md)\n\n![Logo](https://exemple.test/logo.png)`,
      },
    });
    const { container } = render(<ToolConfirmationCard />);
    expect(container).toHaveTextContent(adresse);
    expect(container).toHaveTextContent('../autre.md');
    expect(container.querySelector('a, [href], dd img, dd [src]')).toBeNull();
    expect(screen.getByRole('button', { name: 'Confirmer' })).toBeEnabled();
  });

  it('met en forme la relance Word avant l’accord, avec des liens et des images inertes', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'doc-1', conversationId: 'fil-test',
      tool_name: 'generate_document',
      arguments: {
        format: 'docx',
        content: '# Relance\n\n**Objet :** Devis en attente\n\n[Consulter le devis](https://example.invalid/devis)\n\n![Logo](https://example.invalid/logo.png)',
      },
    });

    render(<ToolConfirmationCard />);

    expect(screen.getByRole('heading', { name: 'Relance' })).toBeVisible();
    expect(screen.getByText('Objet :').tagName).toBe('STRONG');
    expect(screen.getByText('Consulter le devis')).toBeVisible();
    expect(screen.queryByRole('link')).toBeNull();
    expect(screen.queryByRole('img')).toBeNull();
    expect(screen.getByRole('button', { name: 'Confirmer' })).toBeEnabled();
  });
});
