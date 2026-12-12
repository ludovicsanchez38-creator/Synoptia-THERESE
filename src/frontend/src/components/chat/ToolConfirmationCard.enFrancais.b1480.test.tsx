/**
 * B-1480 (vérification au navigateur de B-1437, 26/09) : hors e-mail, agenda
 * et document (B-1454), la carte s'intitulait « Confirmer l'action
 * create_contact » et listait les clés brutes (first_name, last_name).
 */
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({ confirmTool: vi.fn() }));

describe('B-1480 : les actions natives se confirment en français', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil-test' });
    useToolConfirmationStore.setState({ pending: [] });
  });

  it('un contact : titre et champs nommés comme à l’écran', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'c-1', conversationId: 'fil-test',
      tool_name: 'create_contact',
      arguments: { first_name: 'Julien', last_name: 'Garnier', email: 'julien.garnier@example.test' },
    });
    render(<ToolConfirmationCard />);
    expect(screen.getByText('Confirmer la création du contact')).toBeInTheDocument();
    expect(screen.getByText(/^Prénom/)).toBeInTheDocument();
    expect(screen.getByText(/^E-mail/)).toBeInTheDocument();
    expect(screen.queryByText(/create_contact|first_name|last_name/)).toBeNull();
  });

  it('un projet et une recherche web ont leur titre', () => {
    useToolConfirmationStore.getState().add({ confirmation_id: 'p-1', conversationId: 'fil-test', tool_name: 'create_project', arguments: { name: 'Cuisine Roux' } });
    useToolConfirmationStore.getState().add({ confirmation_id: 'w-1', conversationId: 'fil-test', tool_name: 'web_search', arguments: { query: 'prix du chêne' } });
    render(<ToolConfirmationCard />);
    expect(screen.getByText('Confirmer la création du projet')).toBeInTheDocument();
    expect(screen.getByText('Confirmer la recherche sur le web')).toBeInTheDocument();
    expect(screen.queryByText(/create_project|web_search/)).toBeNull();
  });

  it('place les deux choix de la recherche de fichiers en tête et garde le détail exact', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'recherche', conversationId: 'fil-test', tool_name: 'atelier__search_files',
      arguments: { path: '/Formation/Connexion', pattern: '**/*GENTIANE*', excludePatterns: ['archives'] },
    });
    render(<ToolConfirmationCard />);
    const nom = screen.getByText('atelier__search_files');
    expect(screen.getByText('Rechercher des fichiers')).toBeVisible();
    for (const choix of ['Confirmer', 'Annuler']) {
      const bouton = screen.getByRole('button', { name: choix });
      expect(bouton.compareDocumentPosition(nom) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    expect(screen.getByText('/Formation/Connexion')).toBeVisible();
    expect(screen.getByText('**/*GENTIANE*')).toBeVisible();
    expect(screen.getByText('["archives"]')).toBeVisible();
  });

  it('garde la création du dossier et les deux choix ensemble au-dessus de l’accord mémoire', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'notes', conversationId: 'fil-test', tool_name: '202193c6__create_directory',
      arguments: { path: 'notes', recursive: true },
    });
    render(<ToolConfirmationCard />);
    const titre = screen.getByText('Créer le dossier « notes »');
    expect(titre).toBeVisible();
    const entete = titre.closest('.justify-between');
    expect(entete).not.toBeNull();
    for (const nom of ['Confirmer', 'Annuler']) {
      expect(entete).toContainElement(screen.getByRole('button', { name: nom }));
    }
    expect(screen.getByText('202193c6__create_directory')).toBeVisible();
    expect(screen.getByText('notes')).toBeVisible();
    expect(screen.getByText(/recursive/)).toBeVisible();
  });

  it('un outil de connecteur : titre lisible, nom complet gardé en détail', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'm-1', conversationId: 'fil-test', tool_name: '43731338__sequentialthinking', arguments: { thought: 'Étape 1' },
    });
    render(<ToolConfirmationCard />);
    expect(screen.getByText('Confirmer l’outil « sequentialthinking » d’un connecteur')).toBeInTheDocument();
    expect(screen.getByText('43731338__sequentialthinking')).toBeInTheDocument();
  });
});
