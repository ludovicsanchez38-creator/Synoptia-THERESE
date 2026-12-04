import { render, screen, fireEvent } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { MessageBubble } from './MessageBubble';
import { CompetencesDialog } from '../competences/CompetencesDialog';
import type { Message } from '../../stores/chatStore';

const { downloadSkillFileMock, fetchImageObjectUrlMock } = vi.hoisted(() => ({
  downloadSkillFileMock: vi.fn(),
  fetchImageObjectUrlMock: vi.fn(),
}));

vi.mock('../../services/api', async () => {
  const actual = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return {
    ...actual,
    downloadSkillFile: downloadSkillFileMock,
    fetchImageObjectUrl: fetchImageObjectUrlMock,
  };
});

vi.mock('../../services/api/skills', () => ({ listSkills: () => new Promise(() => {}) }));
vi.mock('../../services/api/commands', () => ({ listUserCommands: () => new Promise(() => {}) }));

function makeMessage(over: Partial<Message> = {}): Message {
  return {
    id: 'm1',
    role: 'assistant',
    content: 'Bonjour',
    timestamp: new Date(),
    ...over,
  } as Message;
}

/**
 * B-1479 (recette P-146, lot 5, KO-6) : « aucune voie pour créer une
 * commande personnalisée ». La voie existe, sous chaque réponse, mais le
 * bouton s'appelait « Sauvegarder comme raccourci » (le menu « / », l'aide
 * et la modale parlent de commandes) et n'avait pas de nom accessible.
 */
describe('B-1479 : enregistrer une réponse comme commande', () => {
  it('le bouton porte le nom du geste : « Enregistrer comme commande »', () => {
    const onSave = vi.fn();
    render(<MessageBubble message={makeMessage({ role: 'assistant', content: 'Voici la relance.' })} onSaveAsCommand={onSave} />);
    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer comme commande' }));
    expect(onSave).toHaveBeenCalledTimes(1);
  });
});

// q4 et q5, carte val-2026-12-03-09 : Compétences ouvre les exemples livrés.
describe('B-1479 : la création reste accessible dans Mes commandes', () => {
  it('donne accès au formulaire depuis Mes commandes, sans préparer de message', () => {
    const onChoisir = vi.fn();
    const onCreer = vi.fn();
    render(<CompetencesDialog onClose={vi.fn()} onChoisirCommande={onChoisir} onCreerCommande={onCreer} />);
    expect(screen.queryByRole('button', { name: 'Créer une commande' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Mes commandes' }));
    fireEvent.click(screen.getByRole('button', { name: 'Créer une commande' }));
    expect(onCreer).toHaveBeenCalledOnce();
    expect(onChoisir).not.toHaveBeenCalled();
  });
});
