import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '../../services/api';
import type { EmailAccount, EmailLabel } from '../../services/api';
import { useEmailStore } from '../../stores/emailStore';
import { runTopEscapeHandler } from '../../lib/escapeStack';
import { EmailPanel } from './EmailPanel';

vi.mock('../../services/api', () => ({
  getEmailAuthStatus: vi.fn(),
  listEmailLabels: vi.fn(),
  disconnectEmailAccount: vi.fn(),
}));
vi.mock('./EmailList', () => ({ EmailList: () => null }));

const atelier: EmailAccount = {
  id: 'atelier', email: 'atelier@example.test', provider: 'imap',
  scopes: [], created_at: '2026-11-29', last_sync: null,
};
const bureau = { ...atelier, id: 'bureau', email: 'bureau@example.test' };

function dossier(id: string, name: string): EmailLabel {
  return { id, name, type: 'user', messagesTotal: 0, messagesUnread: 0 };
}

function ouvrirBureau() {
  fireEvent.click(screen.getByRole('button', { name: atelier.email }));
  fireEvent.click(screen.getByRole('button', { name: bureau.email }));
}

describe('dossiers du compte mail sélectionné', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    useEmailStore.setState(useEmailStore.getInitialState(), true);
    useEmailStore.setState({ accounts: [atelier, bureau], currentAccountId: atelier.id });
    vi.mocked(api.getEmailAuthStatus).mockResolvedValue({ connected: true, accounts: [atelier, bureau] });
  });

  it('garde les dossiers du bureau quand la lecture de l’atelier finit après', async () => {
    let terminerAtelier!: (dossiers: EmailLabel[]) => void;
    const lectureAtelier = new Promise<EmailLabel[]>((resolve) => { terminerAtelier = resolve; });
    vi.mocked(api.listEmailLabels)
      .mockReturnValueOnce(lectureAtelier)
      .mockResolvedValueOnce([dossier('devis', 'Devis du bureau')]);
    render(<EmailPanel standalone />);
    await vi.waitFor(() => expect(api.listEmailLabels).toHaveBeenCalledWith(atelier.id));

    ouvrirBureau();
    expect(await screen.findByRole('button', { name: 'Devis du bureau' })).toBeVisible();
    await act(async () => terminerAtelier([dossier('chantiers', 'Chantiers de l’atelier')]));

    expect(screen.getByRole('button', { name: 'Devis du bureau' })).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Chantiers de l’atelier' })).toBeNull();
  });

  it('ignore le refus d’un rafraîchissement de l’atelier après le passage au bureau', async () => {
    let refuserAtelier!: (erreur: Error) => void;
    const lectureAtelier = new Promise<EmailLabel[]>((_, reject) => { refuserAtelier = reject; });
    vi.mocked(api.listEmailLabels)
      .mockResolvedValueOnce([dossier('chantiers', 'Chantiers de l’atelier')])
      .mockReturnValueOnce(lectureAtelier)
      .mockResolvedValueOnce([dossier('devis', 'Devis du bureau')]);
    render(<EmailPanel standalone />);
    await screen.findByRole('button', { name: 'Chantiers de l’atelier' });
    fireEvent.click(screen.getByRole('button', { name: 'Rafraîchir les messages' }));

    ouvrirBureau();
    await screen.findByRole('button', { name: 'Devis du bureau' });
    await act(async () => refuserAtelier(new Error('401 : accès expiré')));

    expect(screen.queryByText(/Impossible de rafraîchir les dossiers/)).toBeNull();
    expect(useEmailStore.getState().needsReauth).toBe(false);
  });

  it('garde les dossiers relus quand on revient à la boîte en cours de lecture', async () => {
    let terminerAncienneLecture!: (dossiers: EmailLabel[]) => void;
    const ancienneLecture = new Promise<EmailLabel[]>((resolve) => { terminerAncienneLecture = resolve; });
    vi.mocked(api.listEmailLabels)
      .mockReturnValueOnce(ancienneLecture)
      .mockResolvedValueOnce([dossier('devis', 'Devis du bureau')])
      .mockResolvedValueOnce([dossier('nouveaux', 'Nouveaux chantiers')]);
    render(<EmailPanel standalone />);
    await vi.waitFor(() => expect(api.listEmailLabels).toHaveBeenCalledWith(atelier.id));

    ouvrirBureau();
    await screen.findByRole('button', { name: 'Devis du bureau' });
    fireEvent.click(screen.getByRole('button', { name: bureau.email }));
    fireEvent.click(screen.getByRole('button', { name: atelier.email }));
    await screen.findByRole('button', { name: 'Nouveaux chantiers' });
    await act(async () => terminerAncienneLecture([dossier('anciens', 'Anciens chantiers')]));

    expect(screen.getByRole('button', { name: 'Nouveaux chantiers' })).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Anciens chantiers' })).toBeNull();
  });

  it('annonce le refus du rafraîchissement de la boîte encore ouverte', async () => {
    vi.mocked(api.listEmailLabels)
      .mockResolvedValueOnce([dossier('chantiers', 'Chantiers de l’atelier')])
      .mockRejectedValueOnce(new Error('Connexion IMAP interrompue'));
    render(<EmailPanel standalone />);
    await screen.findByRole('button', { name: 'Chantiers de l’atelier' });
    fireEvent.click(screen.getByRole('button', { name: 'Rafraîchir les messages' }));

    expect(await screen.findByText('Impossible de rafraîchir les dossiers. Vérifie la connexion du compte.')).toBeVisible();
  });

  it('rend le focus au lecteur après avoir confirmé l’abandon d’une réponse', async () => {
    vi.mocked(api.listEmailLabels).mockResolvedValue([]);
    useEmailStore.setState({ currentMessageId: 'message-atelier' });
    useEmailStore.getState().startComposing(
      ['client@example.test'], 'Re : Devis atelier', 'Bonjour', [], undefined, atelier.id,
    );
    render(<EmailPanel standalone />);

    const fermer = await screen.findByRole('button', { name: 'Fermer la composition' });
    fermer.focus();
    fireEvent.click(fermer);
    fireEvent.click(screen.getByRole('button', { name: 'Oui, abandonner' }));

    const retour = await screen.findByRole('button', { name: 'Revenir à la liste des messages' });
    expect(retour).toHaveFocus();
    expect(useEmailStore.getState().currentAccountId).toBe(atelier.id);
    expect(useEmailStore.getState().currentMessageId).toBe('message-atelier');
  });
});

describe('Déconnexion du courrier', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    useEmailStore.setState(useEmailStore.getInitialState(), true);
    useEmailStore.setState({ accounts: [atelier], currentAccountId: atelier.id, isEmailPanelOpen: true });
    vi.mocked(api.getEmailAuthStatus).mockResolvedValue({ connected: true, accounts: [atelier] });
    vi.mocked(api.listEmailLabels).mockResolvedValue([dossier('devis', 'Devis du jour')]);
    vi.mocked(window.matchMedia).mockReturnValue({ matches: false, addListener: vi.fn(), removeListener: vi.fn() } as unknown as MediaQueryList);
    vi.mocked(api.disconnectEmailAccount).mockResolvedValue(undefined);
  });

  it.each([true, false])('la dernière boîte attend le choix, puis reste débranchée (vue seule %s)', async (standalone) => {
    render(<EmailPanel standalone={standalone} />);
    await screen.findByRole('button', { name: 'Devis du jour' });
    fireEvent.click(screen.getByTitle('Déconnecter ce compte'));
    expect(api.disconnectEmailAccount).not.toHaveBeenCalled();
    const question = await screen.findByRole('alertdialog');
    expect(question).toHaveTextContent(atelier.email);
    expect(question).toHaveTextContent(/messages/i);
    expect(question).toHaveTextContent(/suivis/i);
    fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
    expect(api.disconnectEmailAccount).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTitle('Déconnecter ce compte'));
    vi.mocked(api.getEmailAuthStatus).mockResolvedValue({ connected: false, accounts: [] });
    fireEvent.click(screen.getByRole('button', { name: 'Déconnecter' }));
    await screen.findByRole('button', { name: 'Configurer un compte' });
    expect(api.disconnectEmailAccount).toHaveBeenCalledTimes(1);
    expect(api.disconnectEmailAccount).toHaveBeenCalledWith(atelier.id);
    expect(screen.queryByText('Brancher mes mails')).toBeNull();
    expect(useEmailStore.getState().currentAccountId).toBeNull();
    expect(useEmailStore.getState().labels).toEqual([]);
  });

  it('ne retire que la boîte choisie et rend la main si la requête échoue', async () => {
    const outlook = { ...bureau, provider: 'microsoft' };
    useEmailStore.setState({ accounts: [atelier, outlook] });
    vi.mocked(api.getEmailAuthStatus).mockResolvedValue({ connected: true, accounts: [atelier, outlook] });
    vi.mocked(api.disconnectEmailAccount).mockRejectedValueOnce(new Error('Coupure'));
    render(<EmailPanel standalone />);
    fireEvent.click(await screen.findByRole('button', { name: atelier.email }));
    fireEvent.click(screen.getAllByTitle('Déconnecter ce compte')[1]);
    expect(screen.getByRole('alertdialog')).toHaveTextContent(bureau.email);
    expect(screen.getByRole('alertdialog')).toHaveTextContent(/calendriers/);
    act(() => { runTopEscapeHandler(); });
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(api.disconnectEmailAccount).not.toHaveBeenCalled();
    fireEvent.click(screen.getAllByTitle('Déconnecter ce compte')[1]);
    fireEvent.click(screen.getByRole('button', { name: 'Déconnecter' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/Réessaie/);
    expect(useEmailStore.getState().accounts).toHaveLength(2);
    fireEvent.click(screen.getByRole('button', { name: 'Déconnecter' }));
    await vi.waitFor(() => expect(useEmailStore.getState().accounts).toEqual([atelier]));
    expect(useEmailStore.getState().currentAccountId).toBe(atelier.id);
    expect(vi.mocked(api.disconnectEmailAccount).mock.calls).toEqual([[bureau.id], [bureau.id]]);
  });

  it('une lecture commencée avant la déconnexion ne remet pas la boîte', async () => {
    let terminer!: (valeur: { connected: boolean; accounts: EmailAccount[] }) => void;
    vi.mocked(api.getEmailAuthStatus).mockReturnValueOnce(new Promise(resolve => { terminer = resolve; }));
    render(<EmailPanel standalone />);
    fireEvent.click(await screen.findByTitle('Déconnecter ce compte'));
    fireEvent.click(screen.getByRole('button', { name: 'Déconnecter' }));
    await screen.findByRole('button', { name: 'Configurer un compte' });
    await act(async () => terminer({ connected: true, accounts: [atelier] }));
    expect(useEmailStore.getState().accounts).toEqual([]);
  });
});
