import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { useEmailStore } from '../../stores/emailStore';
import { EmailDetail } from './EmailDetail';
import { EmailCompose } from './EmailCompose';
import { PrototypeExternalActionConfirmationProvider } from '../app/ExternalActionConfirmation';

const { send, getMessage, createDraft } = vi.hoisted(() => ({ send: vi.fn(), getMessage: vi.fn(), createDraft: vi.fn() }));
vi.mock('../../services/api', () => ({ sendEmail: send, getEmailMessage: getMessage, createDraft }));
vi.mock('./ResponseGeneratorModal', () => ({ ResponseGeneratorModal: () => null }));
vi.mock('./EmailPriorityBadge', () => ({ EmailPriorityBadge: () => null }));

function Parcours({ confirmationCommune = true }: { confirmationCommune?: boolean }) {
  const compose = useEmailStore((s) => s.isComposing);
  const contenu = compose ? <EmailCompose /> : <EmailDetail accountId="compte" messageId="message" />;
  return confirmationCommune
    ? <PrototypeExternalActionConfirmationProvider>{contenu}</PrototypeExternalActionConfirmationProvider>
    : contenu;
}

beforeEach(() => {
  vi.clearAllMocks();
  send.mockResolvedValue({ success: true });
  createDraft.mockResolvedValue({ id: 'brouillon-fictif' });
  useEmailStore.getState().clearDraft();
  useEmailStore.setState({
    currentAccountId: 'compte', accounts: [{ id: 'compte', email: 'moi@example.fr', provider: 'imap', scopes: [], created_at: '', last_sync: null }],
    messages: [{ id: 'message', thread_id: 'fil', from_email: 'robot@example.fr', from_name: null, reply_to_emails: ['prospect@example.fr'],
      to_emails: ['moi@example.fr'], cc_emails: ['copie@example.fr'], subject: 'Formulaire', body_plain: 'Ma demande',
      date: '2026-10-28T10:00:00Z', is_read: true, is_starred: false, is_draft: false, has_attachments: false,
      snippet: null, body_html: null, labels: [] }],
  });
});

it('répond au Reply-To et affiche cette adresse avant confirmation, sans envoi anticipé', async () => {
  render(<Parcours />);
  fireEvent.click(screen.getByRole('button', { name: /^Répondre$/ }));
  expect(screen.getByLabelText('À')).toHaveValue('prospect@example.fr');
  fireEvent.click(screen.getByRole('button', { name: /^Envoyer$/ }));
  const carte = screen.getByTestId('external-action-confirmation');
  expect(carte).toHaveTextContent('Reply-To');
  expect(carte).toHaveTextContent('prospect@example.fr');
  expect(within(carte).getByText('À').nextElementSibling).toHaveTextContent('prospect@example.fr');
  expect(send).not.toHaveBeenCalled();
  fireEvent.click(within(carte).getByRole('button', { name: 'Confirmer et envoyer' }));
  await waitFor(() => expect(send).toHaveBeenCalledWith(
    'compte',
    expect.objectContaining({ to: ['prospect@example.fr'] }),
    expect.any(AbortSignal),
  ));
});

it('répond à tous avec Reply-To, les copies et sans son propre compte', () => {
  render(<Parcours />);
  fireEvent.click(screen.getByRole('button', { name: 'Répondre à tous' }));
  expect(screen.getByLabelText('À')).toHaveValue('prospect@example.fr, copie@example.fr');
});

it('garde les destinataires directs relus dans le message complet pour une réponse à tous', async () => {
  useEmailStore.getState().updateMessage('message', { body_plain: null, reply_to_emails: null, to_emails: [] });
  getMessage.mockResolvedValue({
    reply_to_emails: ['prospect@example.fr'],
    to_emails: ['moi@example.fr', 'achats@example.fr'],
    cc_emails: ['copie@example.fr'],
    body_plain: 'Ma demande',
  });
  render(<Parcours />);

  const repondreATous = screen.getByRole('button', { name: 'Répondre à tous' });
  await waitFor(() => expect(repondreATous).toBeEnabled());
  fireEvent.click(repondreATous);
  expect(screen.getByLabelText('À')).toHaveValue('prospect@example.fr, achats@example.fr, copie@example.fr');
});

it('relit les en-têtes des anciens caches avant de permettre la réponse', async () => {
  useEmailStore.getState().updateMessage('message', { reply_to_emails: null });
  getMessage.mockResolvedValue({ reply_to_emails: ['prospect@example.fr'], body_plain: 'Ma demande' });
  render(<Parcours />);
  // 0.90, lot 4 : « Répondre » reste lisible pendant la relecture (aria-disabled,
  // pas `disabled` qui le pâlissait sans explication) ; il le dit, et n'agit pas.
  const repondre = screen.getByRole('button', { name: /^Répondre$/ });
  expect(repondre).toHaveAttribute('aria-disabled', 'true');
  expect(repondre).not.toBeDisabled();
  expect(repondre).toHaveAccessibleDescription('Répondre attend l’adresse de réponse du message, en cours de lecture.');
  fireEvent.click(repondre);
  expect(screen.queryByLabelText('À')).toBeNull();
  await waitFor(() => expect(screen.getByRole('button', { name: /^Répondre$/ })).toHaveAttribute('aria-disabled', 'false'));
  fireEvent.click(screen.getByRole('button', { name: /^Répondre$/ }));
  expect(screen.getByLabelText('À')).toHaveValue('prospect@example.fr');
});

it('sans Reply-To utilise l’expéditeur', () => {
  useEmailStore.getState().updateMessage('message', { reply_to_emails: [] });
  render(<Parcours />);
  fireEvent.click(screen.getByRole('button', { name: /^Répondre$/ }));
  expect(screen.getByLabelText('À')).toHaveValue('robot@example.fr');
});

function ajouterCompteCommercial() {
  useEmailStore.getState().addAccount({
    id: 'commercial', email: 'commercial@example.fr', provider: 'microsoft', scopes: [], created_at: '', last_sync: null,
  });
}

it('insère un modèle éditable et envoie uniquement depuis le compte explicite après confirmation', async () => {
  ajouterCompteCommercial();
  render(<Parcours confirmationCommune={false} />);
  fireEvent.click(screen.getByRole('button', { name: /^Répondre$/ }));
  const compte = screen.getByRole('combobox', { name: 'Compte d’envoi' });
  expect(compte).toHaveValue('compte');
  fireEvent.change(compte, { target: { value: 'commercial' } });
  expect(useEmailStore.getState().currentAccountId).toBe('compte');

  const corps = screen.getByRole<HTMLTextAreaElement>('textbox', { name: 'Corps du message' });
  fireEvent.change(corps, { target: { value: `Merci pour votre retour.${corps.value}` } });
  const modele = screen.getByRole('combobox', { name: 'Modèle de réponse' });
  fireEvent.change(modele, { target: { value: 'devis' } });
  expect(corps.value).not.toContain('Pour préparer votre devis');
  const inserer = screen.getByRole('button', { name: 'Insérer le modèle' });
  inserer.focus();
  fireEvent.click(inserer);
  expect(corps).toHaveFocus();
  expect(corps.value).toContain('Pour préparer votre devis');
  expect(corps.value).toContain('Merci pour votre retour.');
  expect(corps.value).toContain('> Ma demande');
  fireEvent.change(corps, { target: { value: 'Merci, pouvez-vous préciser la quantité ?' } });

  fireEvent.click(screen.getByRole('button', { name: /^Envoyer$/ }));
  let apercu = within(screen.getByRole('dialog', { name: 'Confirmer l’envoi de l’email' }));
  expect(apercu.getByText('Compte d’envoi').nextElementSibling).toHaveTextContent('commercial@example.fr');
  expect(apercu.getByText('Message').nextElementSibling).toHaveTextContent('Merci, pouvez-vous préciser la quantité ?');
  expect(send).not.toHaveBeenCalled();
  fireEvent.click(apercu.getByRole('button', { name: 'Annuler' }));
  expect(send).not.toHaveBeenCalled();
  expect(compte).toHaveValue('commercial');

  fireEvent.click(screen.getByRole('button', { name: /^Envoyer$/ }));
  apercu = within(screen.getByRole('dialog', { name: 'Confirmer l’envoi de l’email' }));
  const confirmer = apercu.getByRole('button', { name: 'Confirmer et envoyer' });
  fireEvent.click(confirmer);
  fireEvent.click(confirmer);
  await waitFor(() => expect(send).toHaveBeenCalledExactlyOnceWith('commercial', expect.objectContaining({
    to: ['prospect@example.fr'], subject: 'Re: Formulaire', body: 'Merci, pouvez-vous préciser la quantité ?',
  }), expect.any(AbortSignal)));
});

it('refuse la confirmation si le compte sélectionné a été déconnecté entre-temps', async () => {
  ajouterCompteCommercial();
  render(<Parcours />);
  fireEvent.click(screen.getByRole('button', { name: /^Répondre$/ }));
  fireEvent.change(screen.getByRole('combobox', { name: 'Compte d’envoi' }), { target: { value: 'commercial' } });
  fireEvent.click(screen.getByRole('button', { name: /^Envoyer$/ }));
  act(() => useEmailStore.getState().removeAccount('commercial'));
  fireEvent.click(screen.getByRole('button', { name: 'Confirmer et envoyer' }));
  expect(await screen.findByText('Le compte d’envoi n’est plus connecté. Choisis un autre compte.')).toBeVisible();
  expect(send).not.toHaveBeenCalled();
  expect(screen.getByLabelText('À')).toHaveValue('prospect@example.fr');
});

it('sauvegarde dans le compte choisi et conserve le compte source de la rédaction assistée', async () => {
  ajouterCompteCommercial();
  render(<Parcours />);
  fireEvent.click(screen.getByRole('button', { name: /^Répondre$/ }));
  act(() => useEmailStore.setState({ draftGenerationId: 'generation-fictive' }));
  fireEvent.change(screen.getByRole('combobox', { name: 'Compte d’envoi' }), { target: { value: 'commercial' } });
  fireEvent.click(screen.getByRole('button', { name: 'Sauvegarder brouillon' }));
  await waitFor(() => expect(createDraft).toHaveBeenCalledExactlyOnceWith('commercial', expect.objectContaining({
    ai_generation_id: 'generation-fictive', ai_generation_source_account_id: 'compte',
  })));
  expect(send).not.toHaveBeenCalled();
});
