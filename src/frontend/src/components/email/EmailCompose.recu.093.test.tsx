/** 0.93 : ce que la Rédaction laisse derrière elle, une fois le mail confirmé. */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { ApiError } from '../../services/api/core';
import { useDemandeDeRedaction } from '../../lib/redactionDuMail';
import { DansLeVolet } from '../../lib/dansLeVolet';
import { useEmailStore } from '../../stores/emailStore';
import { EmailCompose } from './EmailCompose';
import { EmailPanel } from './EmailPanel';

const { sendEmail, verifierEnvoi, etatDesComptes } = vi.hoisted(() => ({
  sendEmail: vi.fn(), verifierEnvoi: vi.fn(), etatDesComptes: vi.fn(),
}));
vi.mock('../../services/api', async () => ({
  ...(await vi.importActual<typeof import('../../services/api')>('../../services/api')),
  sendEmail, getEmailAuthStatus: etatDesComptes, listEmailLabels: vi.fn().mockResolvedValue([]),
}));
vi.mock('../../services/api/suiviReponses', () => ({ verifierEnvoi, suivreReponse: vi.fn(), arreterSuivi: vi.fn() }));
vi.mock('./EmailList', () => ({ EmailList: () => null }));
vi.mock('./wizard', () => ({ EmailSetupWizard: ({ onComplete }: { onComplete: () => void }) => <button onClick={onComplete}>Boîte branchée</button> }));

const compte = (provider: 'gmail' | 'imap') => ({ id: 'c1', email: 'moi@example.test', provider, scopes: [], created_at: '', last_sync: null });
const cliquer = (name: string) => act(async () => { fireEvent.click(screen.getByRole('button', { name })); });

function rediger(provider: 'gmail' | 'imap' = 'gmail', champs = {}) {
  useEmailStore.setState(useEmailStore.getInitialState(), true);
  useEmailStore.setState({
    accounts: [compte(provider)], currentAccountId: 'c1', isComposing: true, draftRecipients: ['client@example.test'],
    draftSubject: 'Devis', draftBody: 'Bonjour', ...champs,
  });
}

beforeEach(() => {
  sendEmail.mockReset();
  verifierEnvoi.mockReset();
});

it('laisse un reçu à vérifier, avec l’identifiant rendu par le serveur', async () => {
  rediger();
  sendEmail.mockResolvedValue({ id: 'm-42', labelIds: ['SENT'] });
  render(<EmailCompose />);
  await cliquer('Envoyer');
  expect(useEmailStore.getState()).toMatchObject({
    isComposing: false,
    dernierEnvoi: { accountId: 'c1', destinataires: ['client@example.test'], objet: 'Devis', messageId: 'm-42' },
  });
});

it('un refus du serveur ne laisse aucun reçu', async () => {
  rediger();
  sendEmail.mockRejectedValue(new ApiError(422, 'Refus', 'Adresse refusée'));
  render(<EmailCompose />);
  await cliquer('Envoyer');
  expect(useEmailStore.getState().dernierEnvoi).toBeNull();
});

it.each([
  ['gmail', 'absent', /il n’est pas parti/, true],
  ['imap', 'absent', /Il a pu partir sans laisser de copie/, false],
  ['imap', 'indisponible', /Je n’ai pas pu lire tes messages envoyés/, false],
] as const)('accusé perdu sur %s, constat %s : le dit sans rien inventer', async (provider, etat, phrase, renvoi) => {
  rediger(provider);
  sendEmail.mockRejectedValue(new TypeError('Failed to fetch'));
  verifierEnvoi.mockResolvedValue({ etat, message: null });
  render(<EmailCompose />);
  await cliquer('Envoyer');
  await cliquer('Vérifier dans mes messages envoyés');
  expect(screen.getByText(phrase)).toBeVisible();
  const envoyer = screen.getByRole('button', { name: 'Envoyer' }) as HTMLButtonElement;
  expect(envoyer.disabled).toBe(!renvoi);
  expect(useEmailStore.getState().draftBody).toBe('Bonjour');
});

it('accusé perdu mais mail retrouvé : la rédaction se ferme sur le reçu', async () => {
  rediger('imap');
  sendEmail.mockRejectedValue(new TypeError('Failed to fetch'));
  const verification = { etat: 'retrouve', message: null };
  verifierEnvoi.mockResolvedValue(verification);
  render(<EmailCompose />);
  await cliquer('Envoyer');
  await cliquer('Vérifier dans mes messages envoyés');
  expect(useEmailStore.getState()).toMatchObject({ isComposing: false, dernierEnvoi: { objet: 'Devis', verification } });
  expect(sendEmail).toHaveBeenCalledTimes(1);
});

it('une réponse dit à quel message elle répond, sauf depuis un autre compte', async () => {
  for (const compteEnvoiId of ['c1', 'c2']) {
    rediger('gmail', { draftReply: { compteReceptionId: 'c1', compteEnvoiId, messageId: 'recu-7' } });
    useEmailStore.setState({ accounts: [compte('gmail'), { ...compte('gmail'), id: 'c2', email: 'autre@example.test' }] });
    sendEmail.mockReset().mockResolvedValue({ id: 'm' });
    const { unmount } = render(<EmailCompose />);
    await cliquer('Envoyer');
    await cliquer('Confirmer et envoyer');
    expect(sendEmail.mock.calls[0][1].en_reponse_a).toBe(compteEnvoiId === 'c1' ? 'recu-7' : undefined);
    unmount();
  }
});

it('brancher sa boîte en pleine rédaction ramène à la rédaction', async () => {
  rediger('imap', { accounts: [], currentAccountId: null });
  etatDesComptes.mockResolvedValue({ connected: false, accounts: [] });
  const avant = useDemandeDeRedaction.getState().numero;
  render(<DansLeVolet.Provider value><EmailPanel standalone /></DansLeVolet.Provider>);
  fireEvent.click(await screen.findByRole('button', { name: 'Configurer un compte' }));
  etatDesComptes.mockResolvedValue({ connected: true, accounts: [compte('imap')] });
  await cliquer('Boîte branchée');
  expect(useDemandeDeRedaction.getState().numero).toBeGreaterThan(avant);
});
