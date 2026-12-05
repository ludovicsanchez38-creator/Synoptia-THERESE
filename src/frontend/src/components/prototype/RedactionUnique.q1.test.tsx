/**
 * Q1 de la carte des personas (Ludo, 05/12 à 19h10) : un seul endroit pour
 * écrire. « Nouveau message » mène à l'onglet Rédaction, qui garde Envoyer,
 * derrière la carte de confirmation. Les acquis de Q7 tiennent : deux onglets,
 * la Rédaction gardée quand on passe à la Boîte ou à une autre vue, jetée
 * seulement quand on la ferme (avec une question si elle a du contenu).
 *
 * Remplace `MailDeuxOnglets.q7.test.tsx`, écrit pour l'ancien formulaire
 * « Destinataire du brouillon » qui ne faisait qu'un brouillon.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({
  getEmailAuthStatus: vi.fn(),
  listEmailLabels: vi.fn(),
  listEmailMessages: vi.fn(),
  sendEmail: vi.fn(),
}));
vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return {
    ...reel,
    ...api,
    listCalendars: vi.fn().mockResolvedValue([]),
    listEvents: vi.fn().mockResolvedValue([]),
    classifyEmail: vi.fn().mockResolvedValue({}),
  };
});

import { _clearEscapeHandlers } from '../../lib/escapeStack';
import { runAction } from '../../lib/actionRegistry';
import { useChatStore } from '../../stores/chatStore';
import { useEmailStore } from '../../stores/emailStore';
import { useNavigationStore } from '../../stores/navigationStore';
import { usePersonalisationStore } from '../../stores/personalisationStore';
import { ConversationCanvasPrototype } from './ConversationCanvasPrototype';

// La première ouverture charge le volet Mail à froid (Suspense) : plus que les 5 s par défaut.
vi.setConfig({ testTimeout: 20_000 });

const COMPTE = { id: 'compte', email: 'camille@atelier-exemple.invalid', provider: 'imap', scopes: [], created_at: '', last_sync: null };

beforeEach(() => {
  vi.clearAllMocks();
  _clearEscapeHandlers();
  api.getEmailAuthStatus.mockResolvedValue({ connected: true, accounts: [COMPTE] });
  api.listEmailLabels.mockResolvedValue([]);
  api.listEmailMessages.mockResolvedValue({ messages: [], nextPageToken: null });
  api.sendEmail.mockResolvedValue({ id: 'parti' });
  useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
  useNavigationStore.setState(useNavigationStore.getInitialState());
  usePersonalisationStore.setState({ modulesMasques: [], barreRepliee: false, skipDashboard: false });
  useEmailStore.setState(useEmailStore.getInitialState(), true);
  useEmailStore.setState({ accounts: [COMPTE], currentAccountId: 'compte' } as never);
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
});

async function laisserPasser() {
  for (let tour = 0; tour < 8; tour++) await act(async () => { await Promise.resolve(); });
}

function onglet(nom: 'Rédaction' | 'Boîte') {
  const visibles = screen.getAllByRole('tab', { name: nom });
  expect(visibles).toHaveLength(1);
  return visibles[0];
}

async function ouvrirLaBoite() {
  render(<ConversationCanvasPrototype />);
  await laisserPasser();
  await act(async () => { runAction('email.open'); });
  await laisserPasser();
  expect(onglet('Boîte')).toHaveAttribute('aria-selected', 'true');
}

async function nouveauMessage() {
  await ouvrirLaBoite();
  const bouton = await screen.findByRole('button', { name: 'Nouveau message' }, { timeout: 8000 });
  await act(async () => { fireEvent.click(bouton); });
  await laisserPasser();
  return screen.findByLabelText('Destinataire');
}

describe('Q1 : un seul endroit pour écrire', () => {
  it('« Nouveau message » mène à l’onglet Rédaction, avec le formulaire qui envoie', async () => {
    await nouveauMessage();
    expect(onglet('Rédaction')).toHaveAttribute('aria-selected', 'true');
    const panneau = screen.getByRole('tabpanel');
    expect(panneau).toHaveAttribute('aria-labelledby', onglet('Rédaction').id);
    expect(within(panneau).getByRole('button', { name: /Envoyer/ })).toBeInTheDocument();
    expect(within(panneau).getByRole('button', { name: /Sauvegarder brouillon/ })).toBeInTheDocument();
    expect(within(panneau).getByLabelText('Corps du message')).toBeInTheDocument();
    expect(within(panneau).queryByText(/rien ne part tant que/)).toBeNull();
    // Un seul formulaire dans tout l'écran.
    expect(screen.getAllByLabelText('Destinataire')).toHaveLength(1);
  });

  it('la colonne ne promet plus « aucun envoi » : rien ne part sans confirmation', async () => {
    await nouveauMessage();
    expect(screen.getByText('Je prépare un message. Tu peux le relire et le corriger : rien ne part sans ta confirmation.')).toBeInTheDocument();
    expect(screen.getByText('Envoi après ta confirmation')).toBeInTheDocument();
    expect(screen.queryByText(/rien ne part d’ici/)).toBeNull();
    expect(screen.queryByText('Brouillon confirmé, aucun envoi')).toBeNull();
  });

  it('Envoyer passe par la carte de confirmation, puis la Boîte revient', async () => {
    const destinataire = await nouveauMessage();
    fireEvent.change(destinataire, { target: { value: 'ines@exemple.invalid' } });
    fireEvent.change(screen.getByLabelText('Objet'), { target: { value: 'Dates' } });
    fireEvent.change(screen.getByLabelText('Corps du message'), { target: { value: 'Le 14 me convient.' } });
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: /Envoyer/ })); });
    const carte = await screen.findByRole('dialog', { name: 'Confirmer l’envoi de l’email' });
    expect(api.sendEmail).not.toHaveBeenCalled();
    await act(async () => { fireEvent.click(within(carte).getByRole('button', { name: 'Confirmer et envoyer' })); });
    await waitFor(() => expect(api.sendEmail).toHaveBeenCalledTimes(1));
    expect(api.sendEmail.mock.calls[0][0]).toBe('compte');
    await laisserPasser();
    await waitFor(() => expect(onglet('Boîte')).toHaveAttribute('aria-selected', 'true'));
    expect(useEmailStore.getState().isComposing).toBe(false);
  });

  it('l’onglet Rédaction depuis la Boîte ouvre le même formulaire', async () => {
    await ouvrirLaBoite();
    await act(async () => { fireEvent.click(onglet('Rédaction')); });
    await laisserPasser();
    expect(await screen.findByLabelText('Destinataire')).toHaveValue('');
    expect(screen.getByRole('button', { name: /Envoyer/ })).toBeInTheDocument();
  });

  it('le verbe Écrire de l’établi mène au même formulaire', async () => {
    render(<ConversationCanvasPrototype />);
    await laisserPasser();
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: /Écrire/ })); });
    await laisserPasser();
    expect(await screen.findByLabelText('Destinataire')).toBeInTheDocument();
    expect(onglet('Rédaction')).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('button', { name: /Envoyer/ })).toBeInTheDocument();
  });
});

describe('Q1 avec les acquis de Q7 : la Rédaction gardée', () => {
  it('de la Rédaction à la Boîte et retour : tout est là, la Boîte le signale', async () => {
    const destinataire = await nouveauMessage();
    fireEvent.change(destinataire, { target: { value: 'ines@exemple.invalid' } });
    fireEvent.change(screen.getByLabelText('Corps du message'), { target: { value: 'Le 14 me convient.' } });
    await act(async () => { fireEvent.click(onglet('Boîte')); });
    await laisserPasser();
    expect(screen.getByTestId('volet-de-vue')).toHaveAttribute('data-vue', 'email');
    const gardee = screen.getByLabelText('Destinataire');
    expect(gardee).not.toBeVisible();
    expect(gardee.closest('[data-redaction-gardee]')).not.toBeNull();
    expect(screen.getByText('Une rédaction est en cours dans l’onglet Rédaction.')).toBeInTheDocument();

    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Reprendre la rédaction' })); });
    await laisserPasser();
    expect(onglet('Rédaction')).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByLabelText('Destinataire')).toHaveValue('ines@exemple.invalid');
    expect(screen.getByLabelText('Corps du message')).toHaveValue('Le 14 me convient.');
  });

  it('un second « Nouveau message » n’écrase pas la rédaction en cours : il y ramène', async () => {
    const destinataire = await nouveauMessage();
    fireEvent.change(destinataire, { target: { value: 'paul@exemple.invalid' } });
    await act(async () => { fireEvent.click(onglet('Boîte')); });
    await laisserPasser();
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Nouveau message' })); });
    await laisserPasser();
    expect(onglet('Rédaction')).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByLabelText('Destinataire')).toHaveValue('paul@exemple.invalid');
  });

  it('Échap dans la Boîte ferme le volet sans jeter la Rédaction gardée', async () => {
    const destinataire = await nouveauMessage();
    fireEvent.change(destinataire, { target: { value: 'lea@exemple.invalid' } });
    await act(async () => { fireEvent.click(onglet('Boîte')); });
    await laisserPasser();
    await act(async () => { fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' }); });
    await laisserPasser();
    expect(screen.queryByTestId('volet-de-vue')).toBeNull();
    await act(async () => { runAction('email.open'); });
    await laisserPasser();
    await act(async () => { fireEvent.click(onglet('Rédaction')); });
    await laisserPasser();
    expect(screen.getByLabelText('Destinataire')).toHaveValue('lea@exemple.invalid');
  });

  it('passer par une autre vue garde aussi la Rédaction', async () => {
    const destinataire = await nouveauMessage();
    fireEvent.change(destinataire, { target: { value: 'lea@exemple.invalid' } });
    await act(async () => { runAction('calendar.open'); });
    await laisserPasser();
    expect(screen.getByTestId('volet-de-vue')).toHaveAttribute('data-vue', 'calendar');
    await act(async () => { runAction('email.open'); });
    await laisserPasser();
    await act(async () => { fireEvent.click(onglet('Rédaction')); });
    await laisserPasser();
    expect(screen.getByLabelText('Destinataire')).toHaveValue('lea@exemple.invalid');
  });

  it('Fermer avec un brouillon pose « Abandonner ce brouillon ? » ; oui : la Boîte revient, vide', async () => {
    const destinataire = await nouveauMessage();
    fireEvent.change(destinataire, { target: { value: 'hugo@exemple.invalid' } });
    const region = destinataire.closest('[data-volet="email"]') as HTMLElement;
    await act(async () => { fireEvent.click(within(region).getByRole('button', { name: /fermer Mail$/i })); });
    const question = await screen.findByRole('dialog', { name: 'Abandonner ce brouillon ?' });
    expect(screen.getByLabelText('Destinataire')).toHaveValue('hugo@exemple.invalid');
    await act(async () => { fireEvent.click(within(question).getByRole('button', { name: 'Oui, abandonner' })); });
    await laisserPasser();
    expect(useEmailStore.getState().isComposing).toBe(false);
    await waitFor(() => expect(onglet('Boîte')).toHaveAttribute('aria-selected', 'true'));
    await act(async () => { fireEvent.click(onglet('Rédaction')); });
    await laisserPasser();
    expect(await screen.findByLabelText('Destinataire')).toHaveValue('');
  });

  it('Fermer une Rédaction vide la ferme sans question', async () => {
    const destinataire = await nouveauMessage();
    const region = destinataire.closest('[data-volet="email"]') as HTMLElement;
    await act(async () => { fireEvent.click(within(region).getByRole('button', { name: /fermer Mail$/i })); });
    await laisserPasser();
    expect(screen.queryByRole('dialog', { name: 'Abandonner ce brouillon ?' })).toBeNull();
    expect(screen.queryByLabelText('Destinataire')).toBeNull();
    expect(useEmailStore.getState().isComposing).toBe(false);
  });
});
