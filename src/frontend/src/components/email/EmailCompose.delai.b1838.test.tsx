/**
 * B-1838 : le délai de 35 s courait à côté de sendEmail. S'il gagnait,
 * l'envoi continuait et un second clic partait encore. S'il perdait,
 * son rejet n'avait plus personne pour l'attraper.
 */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AccordNonEnregistre, ApiError } from '../../services/api/core';
import { useEmailStore } from '../../stores/emailStore';
import { EmailCompose } from './EmailCompose';

const { sendEmailMock } = vi.hoisted(() => ({ sendEmailMock: vi.fn() }));

vi.mock('../../services/api', async () => {
  const actual = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return { ...actual, sendEmail: sendEmailMock, createDraft: vi.fn() };
});

function seedDraft() {
  useEmailStore.setState({
    accounts: [
      { id: 'account-1', email: 'moi@cabinet.fr', provider: 'gmail', scopes: [], created_at: '', last_sync: null },
    ],
    currentAccountId: 'account-1',
    isComposing: true,
    envoiBrouillon: null,
    draftRecipients: ['client@example.fr'],
    draftCc: [],
    draftBcc: [],
    draftSubject: 'Point de suivi',
    draftBody: 'Bonjour, voici le point demandé.',
    draftIsHtml: false,
  });
}

describe('B-1838 : le délai coupe vraiment l’envoi', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    sendEmailMock.mockReset();
    seedDraft();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('abandonne l’appel encore en cours au bout de 35 s et garde le brouillon', async () => {
    let signal: AbortSignal | undefined;
    sendEmailMock.mockImplementation((_compte: string, _email: unknown, recu?: AbortSignal) => {
      signal = recu;
      return new Promise((_resolve, reject) => {
        recu?.addEventListener('abort', () => reject(new DOMException('TIMEOUT', 'AbortError')), { once: true });
      });
    });

    render(<EmailCompose />);
    fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));
    expect(sendEmailMock).toHaveBeenCalledTimes(1);

    await act(async () => { await vi.advanceTimersByTimeAsync(35_000); });

    expect(signal?.aborted).toBe(true);
    expect(screen.getByRole('alert')).toHaveTextContent("Impossible de confirmer l’envoi");
    expect(useEmailStore.getState().isComposing).toBe(true);
    expect(useEmailStore.getState().draftSubject).toBe('Point de suivi');
  });

  it('désarme le délai quand l’envoi finit avant lui', async () => {
    sendEmailMock.mockResolvedValue({ success: true });

    render(<EmailCompose />);
    fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(useEmailStore.getState().isComposing).toBe(false);
    expect(vi.getTimerCount()).toBe(0);
  });

  it('ne renvoie pas le même brouillon quand la confirmation SMTP arrive après le délai', async () => {
    let remises = 0;
    sendEmailMock.mockImplementation((_compte: string, _email: unknown, signal: AbortSignal) =>
      new Promise((resolve, reject) => {
        setTimeout(() => {
          remises += 1;
          resolve({ id: 'copie-envoyée' });
        }, 36_000);
        signal.addEventListener('abort', () => reject(new DOMException('Abandon', 'AbortError')), { once: true });
      }),
    );

    const vue = render(<EmailCompose />);
    fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(35_000); });
    vue.unmount();
    render(<EmailCompose />);
    fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(37_000); });

    expect({ demandes: sendEmailMock.mock.calls.length, remises }).toEqual({ demandes: 1, remises: 1 });
    expect(screen.getByRole('button', { name: 'Envoyer' })).toBeDisabled();
    expect(screen.getByRole('alert')).toHaveTextContent(/a peut-être déjà été envoyé.*Envoyés/);
    expect(useEmailStore.getState().draftSubject).toBe('Point de suivi');
  });

  it.each([
    ['délai API à 30 s', new DOMException('Délai de 30000 ms dépassé', 'TimeoutError'), true],
    ['abandon de lecture', new DOMException('Lecture interrompue', 'AbortError'), true],
    ['coupure réseau', new TypeError('Load failed'), true],
    ['réponse incomplète', new SyntaxError('Unexpected end of JSON input'), true],
    ['tentative déjà enregistrée', new ApiError(409, 'Conflict'), true],
    ['erreur interne après la demande', new ApiError(500, 'Internal Server Error'), true],
    ['réponse SMTP inconnue', new ApiError(502, 'Bad Gateway'), true],
    ['proxy sans confirmation', new ApiError(504, 'Gateway Timeout'), true],
    ['limite de taille explicite', new ApiError(413, 'Content Too Large'), false],
    ['saisie refusée', new ApiError(422, 'Unprocessable Content'), false],
    ['accord non enregistré', new AccordNonEnregistre('Accord refusé', null), false],
  ] as const)('traite %s sans confondre reprise et double envoi', async (_nom, erreur, incertain) => {
    sendEmailMock.mockRejectedValueOnce(erreur).mockResolvedValueOnce({ id: 'copie-envoyée' });

    render(<EmailCompose />);
    const envoyer = screen.getByRole('button', { name: 'Envoyer' });
    fireEvent.click(envoyer);
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });

    expect(useEmailStore.getState().draftSubject).toBe('Point de suivi');
    expect((envoyer as HTMLButtonElement).disabled).toBe(incertain);
    expect(screen.getByRole('alert')).toHaveTextContent(incertain ? /Envoyés/ : erreur.message);
    fireEvent.click(envoyer);
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(sendEmailMock).toHaveBeenCalledTimes(incertain ? 1 : 2);
    expect(useEmailStore.getState().isComposing).toBe(incertain);
  });

  it('laisse intact le nouveau brouillon quand le compte quitté termine son envoi', async () => {
    let confirmer!: (resultat: { id: string }) => void;
    sendEmailMock.mockImplementationOnce(() => new Promise(resolve => { confirmer = resolve; }));
    render(<EmailCompose />);
    fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));

    act(() => {
      const { setCurrentAccount, startComposing } = useEmailStore.getState();
      setCurrentAccount('autre-compte');
      startComposing(['nouveau@example.fr'], 'Autre message', 'Autre contenu');
    });
    await act(async () => { confirmer({ id: 'copie-envoyée' }); });

    expect(useEmailStore.getState().draftSubject).toBe('Autre message');
    expect(useEmailStore.getState().isComposing).toBe(true);
    expect(screen.getByRole('button', { name: 'Envoyer' })).toBeEnabled();
  });
});
