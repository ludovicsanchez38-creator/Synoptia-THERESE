/**
 * THÉRÈSE 0.90, lot 4, Q7 de Ludo (05/12) : le volet Mail a deux onglets,
 * Rédaction et Boîte.
 *
 * Avant, le volet montrait soit la rédaction du parcours Écrire, soit la
 * boîte, et passer de l'une à l'autre jetait le brouillon sans rien dire. La
 * Rédaction reste maintenant montée, masquée, quand on passe à la Boîte ou à
 * une autre vue ; elle revient avec ce qui était écrit. Seule une fermeture
 * de la Rédaction elle-même (Fermer, Échap, second appui sur Mail) la jette,
 * comme avant.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return {
    ...reel,
    getEmailAuthStatus: vi.fn().mockResolvedValue({ authenticated: false, accounts: [] }),
    listCalendars: vi.fn().mockResolvedValue([]),
    listEvents: vi.fn().mockResolvedValue([]),
  };
});

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { runAction } from '../../lib/actionRegistry';
import { useChatStore } from '../../stores/chatStore';
import { useEmailStore } from '../../stores/emailStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

beforeEach(() => {
  vi.clearAllMocks();
  _clearEscapeHandlers();
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useNavigationStore.setState(useNavigationStore.getInitialState());
  usePersonalisationStore.setState({ modulesMasques: [], barreRepliee: false, skipDashboard: false });
  useEmailStore.setState({ accounts: [], currentAccountId: null, needsReauth: false } as never);
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
});

async function laisserPasser() {
  for (let tour = 0; tour < 6; tour++) await act(async () => { await Promise.resolve(); });
}

async function ecrire() {
  render(<ConversationCanvasPrototype />);
  await laisserPasser();
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: /Écrire/ })); });
  return screen.findByLabelText('Destinataire du brouillon');
}

function ongletDuMail(nom: 'Rédaction' | 'Boîte') {
  const visibles = screen.getAllByRole('tab', { name: nom });
  expect(visibles).toHaveLength(1);
  return visibles[0];
}

describe('Q7 : Rédaction et Boîte, deux onglets du volet Mail', () => {
  it('la Rédaction porte les deux onglets, Rédaction choisie', async () => {
    await ecrire();
    const liste = screen.getByRole('tablist', { name: 'Mail' });
    expect(within(liste).getAllByRole('tab').map((o) => o.textContent)).toEqual(['Rédaction', 'Boîte']);
    expect(ongletDuMail('Rédaction')).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', ongletDuMail('Rédaction').id);
    // L'onglet nomme l'écran et mène à la Boîte : ni second titre, ni « Ouvrir Mail » en pied.
    const panneau = screen.getByRole('tabpanel');
    expect(within(panneau).queryByRole('heading', { name: 'Rédaction' })).toBeNull();
    expect(within(panneau).queryByRole('button', { name: /Ouvrir Mail/ })).toBeNull();
    expect(within(panneau).getByText(/rien ne part tant que tu ne l’envoies pas/)).toBeInTheDocument();
  });

  it('de la Rédaction à la Boîte et retour : le brouillon est toujours là', async () => {
    const destinataire = await ecrire();
    fireEvent.change(destinataire, { target: { value: 'ines@exemple.invalid' } });
    fireEvent.change(screen.getByLabelText('Corps du brouillon'), { target: { value: 'Le 14 me convient.' } });

    await act(async () => { fireEvent.click(ongletDuMail('Boîte')); });
    await laisserPasser();
    const volet = screen.getByTestId('volet-de-vue');
    expect(volet).toHaveAttribute('data-vue', 'email');
    expect(ongletDuMail('Boîte')).toHaveAttribute('aria-selected', 'true');
    expect(document.activeElement).toBe(ongletDuMail('Boîte'));
    // La Rédaction n'est plus visible, mais elle n'est pas démontée.
    const gardee = screen.getByLabelText('Destinataire du brouillon');
    expect(gardee).not.toBeVisible();
    expect(gardee.closest('[data-redaction-gardee]')).not.toBeNull();

    await act(async () => { fireEvent.click(ongletDuMail('Rédaction')); });
    await laisserPasser();
    expect(screen.getByLabelText('Destinataire du brouillon')).toHaveValue('ines@exemple.invalid');
    expect(screen.getByLabelText('Corps du brouillon')).toHaveValue('Le 14 me convient.');
    expect(document.activeElement).toBe(ongletDuMail('Rédaction'));
  });

  it('depuis la Boîte sans rédaction en cours, l’onglet Rédaction en ouvre une', async () => {
    render(<ConversationCanvasPrototype />);
    await laisserPasser();
    await act(async () => { runAction('email.open'); });
    await laisserPasser();
    expect(ongletDuMail('Boîte')).toHaveAttribute('aria-selected', 'true');
    await act(async () => { fireEvent.click(ongletDuMail('Rédaction')); });
    expect(await screen.findByLabelText('Destinataire du brouillon')).toHaveValue('');
  });

  it('Échap dans la Boîte ferme le volet sans jeter la Rédaction gardée', async () => {
    const destinataire = await ecrire();
    fireEvent.change(destinataire, { target: { value: 'lea@exemple.invalid' } });
    await act(async () => { fireEvent.click(ongletDuMail('Boîte')); });
    await laisserPasser();
    await act(async () => { fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' }); });
    await laisserPasser();
    expect(screen.queryByTestId('volet-de-vue')).toBeNull();
    await act(async () => { runAction('email.open'); });
    await laisserPasser();
    await act(async () => { fireEvent.click(ongletDuMail('Rédaction')); });
    expect(screen.getByLabelText('Destinataire du brouillon')).toHaveValue('lea@exemple.invalid');
  });

  it('passer par une autre vue garde aussi la Rédaction', async () => {
    const destinataire = await ecrire();
    fireEvent.change(destinataire, { target: { value: 'paul@exemple.invalid' } });
    await act(async () => { runAction('calendar.open'); });
    await laisserPasser();
    expect(screen.getByTestId('volet-de-vue')).toHaveAttribute('data-vue', 'calendar');
    await act(async () => { runAction('email.open'); });
    await laisserPasser();
    await act(async () => { fireEvent.click(ongletDuMail('Rédaction')); });
    expect(screen.getByLabelText('Destinataire du brouillon')).toHaveValue('paul@exemple.invalid');
  });

  it('Fermer la Rédaction la jette, comme avant : la suivante repart de zéro', async () => {
    const destinataire = await ecrire();
    fireEvent.change(destinataire, { target: { value: 'hugo@exemple.invalid' } });
    const region = destinataire.closest('[data-volet="email"]') as HTMLElement;
    await act(async () => { fireEvent.click(within(region).getByRole('button', { name: /fermer Mail$/i })); });
    await laisserPasser();
    expect(screen.queryByLabelText('Destinataire du brouillon')).toBeNull();
    await act(async () => { runAction('email.open'); });
    await laisserPasser();
    await act(async () => { fireEvent.click(ongletDuMail('Rédaction')); });
    expect(await screen.findByLabelText('Destinataire du brouillon')).toHaveValue('');
  });
});
