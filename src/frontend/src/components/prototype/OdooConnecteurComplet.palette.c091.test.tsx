/**
 * 0.91, point 17 quater, suite (Ludo, carte val-2026-12-07-14, q2) : taper
 * « Odoo » dans Rechercher propose aussi le connecteur complet, qui ouvre le
 * catalogue sur le préréglage Odoo.
 *
 * Ce fichier monte la coque entière : il demande `remark-gfm`, absent du
 * node_modules partagé de DQ SYN le 07/12 (il ne se charge pas là).
 */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { useChatStore } from '../../stores/chatStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePanelStore } from '../../stores/panelStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

describe('0.91 : « Odoo » dans Rechercher', () => {
  beforeEach(() => {
    _clearEscapeHandlers();
    window.history.replaceState({}, '', '/?interface=conversation-canvas');
    useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
    useNavigationStore.setState(useNavigationStore.getInitialState());
    usePersonalisationStore.setState({ modulesMasques: [], barreRepliee: false, skipDashboard: false });
    usePanelStore.getState().closeSettings();
  });

  it('dans Rechercher, « Odoo » propose le connecteur complet, qui ouvre le catalogue sur Odoo', async () => {
    render(<ConversationCanvasPrototype />);
    fireEvent.click(screen.getByRole('button', { name: /^Rechercher(Ctrl\+K|⌘K)$/ }));
    const champ = screen.getByRole('combobox', {
      name: 'Rechercher une commande, une capacité, un contact, un projet ou une conversation',
    });
    await act(async () => { fireEvent.change(champ, { target: { value: 'Odoo' } }); });
    const options = screen.getAllByRole('option');
    expect(options.some((o) => (o.textContent ?? '').includes('Connecter Odoo'))).toBe(true);
    const complet = options.find((o) => (o.textContent ?? '').includes('Odoo, connecteur complet'));
    expect(complet, 'entrée absente de Rechercher').toBeDefined();
    await act(async () => { fireEvent.click(complet!); });
    const etat = usePanelStore.getState();
    expect({
      ouvert: etat.showSettings,
      onglet: etat.requestedSettingsTab,
      section: etat.requestedSettingsSection,
    }).toEqual({ ouvert: true, onglet: 'tools', section: 'catalogueOdoo' });
  });

});
