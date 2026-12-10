/** B-1726 : la bibliothèque ouverte est un vrai dialogue modal. */
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../memory/ContactModal', () => ({ ContactModal: () => null }));
vi.mock('../memory/ProjectModal', () => ({ ProjectModal: () => null }));
vi.mock('../settings/SettingsModal', () => ({ SettingsModal: () => null }));
vi.mock('../atelier/AtelierPanel', () => ({ AtelierPanel: () => null }));
vi.mock('../../services/api/commands', () => ({
  createUserCommand: vi.fn(),
  listUserCommands: vi.fn(),
}));
vi.mock('../prompts/PromptLibrary', () => ({
  PromptLibrary: ({ onClose }: { onClose: () => void }) => (
    <><input aria-label="Rechercher un prompt" /><button onClick={onClose}>Fermer la bibliothèque</button></>
  ),
}));

import { usePanelStore } from '../../stores/panelStore';
import { createUserCommand, listUserCommands } from '../../services/api/commands';
import { PanelContainer } from './PanelContainer';

describe('B-1726 : bibliothèque modale', () => {
  beforeEach(() => {
    usePanelStore.setState({ showPromptLibrary: false, showSaveCommand: false, saveCommandData: null });
  });
  afterEach(() => {
    cleanup();
    act(() => usePanelStore.setState({ showPromptLibrary: false }));
  });

  it('isole le fond, piège le clavier et restitue le focus à la fermeture', async () => {
    render(<><button type="button">Déclencheur</button><PanelContainer onUserCommandsRefresh={() => {}} /></>);
    const declencheur = screen.getByRole('button', { name: 'Déclencheur' });
    declencheur.focus();
    act(() => usePanelStore.getState().openPromptLibrary());

    const dialogue = await screen.findByRole('dialog', { name: 'Bibliothèque de prompts' });
    expect(dialogue).toHaveAttribute('aria-modal', 'true');
    expect(declencheur.closest('[inert]')).not.toBeNull();
    expect(dialogue).toContainElement(document.activeElement as HTMLElement);

    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Bibliothèque de prompts' })).toBeNull());
    expect(declencheur).toHaveFocus();
    expect(declencheur.closest('[inert]')).toBeNull();
  });
});

it('B-1056 : la commande reçoit le focus, le piège et nomme sa fermeture', async () => {
  usePanelStore.setState({ showSaveCommand: true, saveCommandData: { userPrompt: 'Résume ce document.', assistantContent: 'Résumé factice' } });
  render(<PanelContainer onUserCommandsRefresh={vi.fn()} />);
  const dialogue = await screen.findByRole('dialog', { name: 'Enregistrer comme commande' });
  expect(dialogue).toContainElement(document.activeElement as HTMLElement);
  expect(screen.getByRole('button', { name: 'Fermer la commande' })).toBeInTheDocument();
});

it.each(['Résumer ce courrier', 'Relire le devis', 'Préparer un rendez-vous', 'Expliquer la facture', 'Classer cette note', 'Lister les travaux', 'Traduire le paragraphe', 'Comparer les offres', 'Rédiger une relance', 'Préparer la visite'])('Rejeu B-1056 : %s', async (userPrompt) => {
  usePanelStore.setState({ showPromptLibrary: false, showSaveCommand: true, saveCommandData: { userPrompt, assistantContent: 'Réponse factice capturée' } });
  render(<PanelContainer onUserCommandsRefresh={vi.fn()} />);
  const dialogue = await screen.findByRole('dialog', { name: 'Enregistrer comme commande' });
  expect(dialogue).toContainElement(document.activeElement as HTMLElement);
  expect(screen.getByRole('button', { name: 'Fermer la commande' })).toHaveAttribute('type', 'button');
  fireEvent.keyDown(document, { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Enregistrer comme commande' })).toBeNull());
});

it('enregistre la méthode réutilisable et la prépare pour le menu / (gestes Lite 39 et 41)', async () => {
  const demande = 'À partir de la démarche que nous venons de valider, propose un skill réutilisable. '
    + 'Il doit préciser quand l’utiliser, les questions à poser, les sources nécessaires, les étapes, '
    + 'le format du résultat et les contrôles. Sépare la méthode des données de cet exemple. '
    + 'Montre-moi le skill avant de l’enregistrer.';
  const methode = '## Partie 1 - La méthode\n\n1. Demande les sources.\n2. Vérifie chaque décision.';
  const exemple = '## Partie 2 - Les données de cet exemple (à garder hors du skill)\n\nMarché de Noël.';
  usePanelStore.getState().openSaveCommand(demande, `Voici le skill proposé. Rien n'est enregistré pour l'instant.\n\n${methode}\n\n---\n\n${exemple}`);
  const actualiser = vi.fn();
  vi.mocked(listUserCommands).mockImplementation(async () => [
    { name: 'preparer-reunion', description: '', category: 'general', icon: '', show_on_home: false,
      content: vi.mocked(createUserCommand).mock.calls.at(-1)?.[0].content ?? '' },
  ]);
  render(<PanelContainer onUserCommandsRefresh={actualiser} />);

  expect(screen.getByLabelText(/^Prompt \/ Contenu/)).toHaveValue(methode);
  expect(screen.getByLabelText('Description')).toHaveValue('Réutilise la méthode de cette conversation.');
  fireEvent.change(screen.getByLabelText(/^Nom/), { target: { value: 'preparer-reunion' } });
  fireEvent.click(screen.getByRole('button', { name: 'Sauvegarder' }));

  await waitFor(() => expect(createUserCommand).toHaveBeenCalledWith(expect.objectContaining({
    name: 'preparer-reunion', content: methode, show_on_home: false,
  })));
  await waitFor(() => expect(actualiser).toHaveBeenCalledWith([
    expect.objectContaining({ name: 'preparer-reunion', prefix: methode }),
  ]));
});
