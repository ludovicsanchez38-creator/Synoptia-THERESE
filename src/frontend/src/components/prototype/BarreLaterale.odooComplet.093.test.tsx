/**
 * 0.93 (décision de Ludo du 22/12) : « Connecter Odoo », dans la barre, ouvrait le Pont
 * (Odoo 19 seulement, un client à la fois), alors que la conversation se sert du
 * connecteur complet, caché dans Paramètres.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { useChatStore } from '../../stores/chatStore';
import { useCRMStore } from '../../stores/crmStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePanelStore } from '../../stores/panelStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

const groupe = (id: string) => document.querySelector<HTMLButtonElement>(`[data-entree="groupe:${id}"]`) as HTMLElement;

beforeEach(() => {
  _clearEscapeHandlers();
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useNavigationStore.setState(useNavigationStore.getInitialState());
  usePersonalisationStore.setState({ modulesMasques: [], barreRepliee: false, skipDashboard: false });
  usePanelStore.getState().closeSettings();
  useCRMStore.getState().setActiveTab('pipeline');
});

it('« Connecter Odoo » de la barre ouvre le connecteur complet, pas le Pont', async () => {
  render(<ConversationCanvasPrototype />);
  fireEvent.click(groupe('rubriques'));
  fireEvent.click(groupe('connecteurs'));
  const connecteurs = within(screen.getByRole('group', { name: 'Connecteurs' }));
  await act(async () => { fireEvent.click(connecteurs.getByRole('button', { name: 'Connecter Odoo' })); });
  const etat = usePanelStore.getState();
  expect([etat.showSettings, etat.requestedSettingsTab, etat.requestedSettingsSection]).toEqual([true, 'tools', 'catalogueOdoo']);
  expect(useCRMStore.getState().activeTab).toBe('pipeline');
});

it('le Pont se trouve toujours dans Rechercher, sous un nom qui dit sa limite', async () => {
  render(<ConversationCanvasPrototype />);
  fireEvent.click(screen.getByRole('button', { name: /^Rechercher(Ctrl\+K|⌘K)$/ }));
  const champ = screen.getByRole('combobox', { name: /^Rechercher une commande/ });
  await act(async () => { fireEvent.change(champ, { target: { value: 'Odoo' } }); });
  const pont = screen.getAllByRole('option').find((o) => (o.textContent ?? '').includes('Odoo 19 par le Pont'));
  await act(async () => { fireEvent.click(pont as HTMLElement); });
  expect(useCRMStore.getState().activeTab).toBe('odoo');
  expect(usePanelStore.getState().showSettings).toBe(false);
});
