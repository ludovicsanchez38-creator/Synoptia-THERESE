/**
 * Q5 de la carte des personas (Ludo, 05/12 à 19h10), côté coque : la demande
 * posée par le nom d'un expéditeur ouvre le volet Clients, onglet Activités,
 * sur la fiche en lecture de ce contact.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...reel, listProjects: vi.fn().mockResolvedValue([]), listActivities: vi.fn().mockResolvedValue([]) };
});

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { demanderLaFicheClient, useDemandeDeFicheClient } from '../../lib/demandeDeFicheClient';
import { _viderSaisiesEnCours, inscrireSaisieEnCours } from '../../lib/saisieEnCours';
import { useChatStore } from '../../stores/chatStore';
import { useContactsStore } from '../../stores/contactsStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

const INES = {
  id: 'c-ines', first_name: 'Inès', last_name: 'Modèle', company: null, email: 'ines@exemple.invalid',
  phone: null, address: null, notes: null, tags: null, scope: 'global', stage: 'discovery', score: 10,
  source: null, last_interaction: null, created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z',
} as never;

beforeEach(() => {
  _clearEscapeHandlers();
  _viderSaisiesEnCours();
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useNavigationStore.setState(useNavigationStore.getInitialState());
  usePersonalisationStore.setState({ skipDashboard: false, barreRepliee: false, modulesMasques: [] });
  useContactsStore.setState({ contacts: [INES], selectedContactId: null, loaded: true, loading: false, error: null } as never);
  useDemandeDeFicheClient.setState({ contactId: null });
});
afterEach(() => { _clearEscapeHandlers(); _viderSaisiesEnCours(); });

describe('Q5 : le nom de l’expéditeur ouvre la fiche dans Clients', () => {
  it('ouvre Clients, onglet Activités, sur la fiche du contact', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { demanderLaFicheClient('c-ines'); });
    const volet = screen.getByRole('region', { name: 'Clients' });
    expect(within(volet).getByRole('tab', { name: 'Activités' })).toHaveAttribute('aria-selected', 'true');
    expect(useContactsStore.getState().selectedContactId).toBe('c-ines');
    expect(await within(volet).findByRole('region', { name: 'Fiche de Inès Modèle' })).toBeInTheDocument();
    expect(within(volet).getByRole('button', { name: 'Modifier' })).toBeInTheDocument();
    expect(useDemandeDeFicheClient.getState().contactId).toBeNull();
  });

  it('une saisie du Mail qu’on garde retient la fiche', async () => {
    render(<ConversationCanvasPrototype />);
    await act(async () => { fireEvent.click(within(screen.getByRole('group', { name: 'Vues' })).getByRole('button', { name: 'Mail' })); });
    const brouillon = document.createElement('form');
    screen.getByRole('region', { name: 'Mail' }).append(brouillon);
    const garde = vi.fn(() => true);
    inscrireSaisieEnCours(garde, () => brouillon);
    await act(async () => { demanderLaFicheClient('c-ines'); });
    expect(garde).toHaveBeenCalled();
    expect(screen.queryByRole('region', { name: 'Clients' })).toBeNull();
    expect(screen.getByRole('region', { name: 'Mail' })).toBeInTheDocument();
    expect(useContactsStore.getState().selectedContactId).toBeNull();
  });
});
