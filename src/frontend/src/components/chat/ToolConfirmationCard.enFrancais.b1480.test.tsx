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

  it.each(['/Formation/Mon premier projet', '/Formation/' + 'sous-dossier/'.repeat(20) + 'Mon premier projet'])(
    'j-parite-058, distingue la liste du dossier de la promesse d’enregistrer une page (%s)',
    chemin => {
      useToolConfirmationStore.getState().add({
        confirmation_id: 'liste', conversationId: 'fil-test', tool_name: 'atelier__list_directory',
        arguments: { path: chemin },
      });
      render(<ToolConfirmationCard />);
      const titre = screen.getByText('Lister le contenu du dossier');
      const limite = screen.getByText('Cet accord ne crée aucun fichier.');
      expect(titre).toBeVisible();
      expect(limite).toBeVisible();
      expect(screen.getByText('atelier__list_directory')).toBeVisible();
      expect(screen.getByText(chemin)).toBeVisible();
      const confirmation = screen.getByRole('button', { name: 'Confirmer' });
      expect(confirmation).toHaveAccessibleDescription(/Lister le contenu du dossier.*ne crée aucun fichier/);
      expect(confirmation).toHaveAccessibleDescription(expect.stringContaining(chemin));
      for (const bouton of [confirmation, screen.getByRole('button', { name: 'Annuler' })]) {
        expect(limite.compareDocumentPosition(bouton) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      }
    },
  );

  it('montre le fichier visé et le risque de remplacement avant les choix du connecteur', () => {
    const chemin = '/Formation/mon-agent/essai.txt';
    useToolConfirmationStore.getState().add({
      confirmation_id: 'ecriture', conversationId: 'fil-test', tool_name: 'atelier__write_file',
      arguments: { content: 'test', path: chemin },
    });
    render(<ToolConfirmationCard />);
    const titre = screen.getByText('Écrire dans « /Formation/mon-agent/essai.txt »');
    const avis = screen.getByText('Si ce fichier existe déjà, son contenu risque d’être remplacé.');
    expect(titre).toBeVisible();
    expect(avis).toBeVisible();
    for (const choix of ['Confirmer', 'Annuler']) {
      const bouton = screen.getByRole('button', { name: choix });
      expect(titre.compareDocumentPosition(bouton) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(avis.compareDocumentPosition(bouton) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    expect(screen.getByRole('button', { name: 'Confirmer' })).toHaveAccessibleDescription(
      /mon-agent\/essai.txt.*Si ce fichier existe déjà/
    );
    expect(screen.getByText('atelier__write_file')).toBeVisible();
    expect(screen.getByText(chemin)).toBeVisible();
    expect(screen.getByText('test')).toBeVisible();
  });

  it('garde le nom et les deux choix en tête sur un chemin long et annonce la cible complète', () => {
    const chemin = '/Formation/' + 'dossier/'.repeat(20) + 'mon-agent/essai.txt';
    useToolConfirmationStore.getState().add({
      confirmation_id: 'long', conversationId: 'fil-test', tool_name: 'atelier__write_file',
      arguments: { path: chemin, content: 'test' },
    });
    render(<ToolConfirmationCard />);
    const nom = screen.getByText('Écrire dans « essai.txt »');
    expect(screen.getByText('Dossier « mon-agent »')).toBeVisible();
    expect(nom).toBeVisible();
    expect(screen.getByText(chemin)).toBeVisible();
    const bouton = screen.getByRole('button', { name: 'Confirmer' });
    expect(bouton.getAttribute('aria-describedby')?.split(' ').map(
      id => document.getElementById(id)?.textContent
    ).join(' ')).toContain(chemin);
    expect(bouton).toHaveAccessibleDescription(/risque d’être remplacé/);
  });

  it('ne prête pas le risque de remplacement à la lecture par le même connecteur', () => {
    useToolConfirmationStore.getState().add({
      confirmation_id: 'lecture', conversationId: 'fil-test', tool_name: 'atelier__read_file',
      arguments: { path: '/Formation/mon-agent/essai.txt' },
    });
    render(<ToolConfirmationCard />);
    expect(screen.getByText('atelier__read_file')).toBeVisible();
    expect(screen.queryByText(/risque d’être remplacé/)).toBeNull();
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
