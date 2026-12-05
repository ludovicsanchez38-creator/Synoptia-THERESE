import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { AccessibilityTab } from '../settings/AccessibilityTab';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';
import { ouvrirLeCatalogue, deplierLesRubriques } from '../../test/barreDeLaCoque';

function casesDesModules() {
  return within(screen.getByRole('group', { name: 'Modules affichés' }));
}

async function monterAccueil() {
  const rendu = render(<ConversationCanvasPrototype />);
  await act(async () => { await Promise.resolve(); });
  return rendu;
}

beforeEach(() => {
  vi.clearAllMocks();
  _clearEscapeHandlers();
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useNavigationStore.getState().retourAccueil();
  usePersonalisationStore.setState(usePersonalisationStore.getInitialState());
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
});

describe('Affichage par métier', () => {
  it('masque un module dans l’accueil et les suggestions, mais permet de le retrouver et de l’ouvrir', async () => {
    const accueil = await monterAccueil();
    const rail = within(screen.getByRole('navigation', { name: 'Navigation principale' }));
    deplierLesRubriques(); // Q10 (05/12) : rubriques repliées par défaut.
    expect(rail.getByRole('button', { name: 'Projets' })).toBeVisible();

    const reglages = render(<AccessibilityTab />);
    fireEvent.click(casesDesModules().getByRole('checkbox', { name: 'Projets' }));
    reglages.unmount();

    expect(rail.queryByRole('button', { name: 'Projets' })).toBeNull();
    expect(rail.getByRole('button', { name: 'Paramètres' })).toBeVisible();
    fireEvent.click(within(accueil.container).getByRole('button', { name: /Rechercher/ }));
    expect(screen.queryByRole('option', { name: /Projets/ })).toBeNull();
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'projets' } });
    fireEvent.click(screen.getByRole('option', { name: /^Projets/ }));
    await waitFor(() => expect(useNavigationStore.getState().activeView).toBe('projects'));
  });

  it('applique le préréglage terrain, autorise un ajustement et rétablit toutes les cases', async () => {
    render(<AccessibilityTab />);
    const modules = casesDesModules();
    const facturation = modules.getByRole('checkbox', { name: 'Devis et factures' });
    const agenda = modules.getByRole('checkbox', { name: 'Agenda' });
    expect(facturation).toBeChecked();
    fireEvent.click(modules.getByRole('button', { name: 'Technico-commercial' }));
    expect(facturation).not.toBeChecked();
    expect(agenda).toBeChecked();
    fireEvent.click(agenda);
    expect(agenda).not.toBeChecked();
    fireEvent.click(modules.getByRole('button', { name: 'Tout afficher' }));
    expect(modules.getAllByRole('checkbox').every((caseModule) => (caseModule as HTMLInputElement).checked)).toBe(true);
  });

  it('garde les capacités masquées dans le catalogue complet', async () => {
    await monterAccueil();
    const reglages = render(<AccessibilityTab />);
    fireEvent.click(casesDesModules().getByRole('checkbox', { name: 'Tâches' }));
    reglages.unmount();

    ouvrirLeCatalogue();
    const catalogue = within(screen.getByRole('dialog', { name: 'Capacités' }));
    expect(catalogue.queryByRole('button', { name: /^Tâches/ })).toBeNull();
    fireEvent.click(catalogue.getByRole('checkbox', { name: 'Afficher les modules masqués' }));
    await waitFor(() => expect(catalogue.getByRole('button', { name: /^Tâches/ })).toBeVisible());
  });
});
