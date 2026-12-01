import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '../../services/api';
import type { EmailAccount, EmailLabel } from '../../services/api';
import { useEmailStore } from '../../stores/emailStore';
import { EmailPanel } from './EmailPanel';

vi.mock('../../services/api', () => ({
  getEmailAuthStatus: vi.fn(),
  listEmailLabels: vi.fn(),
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
