/**
 * Le chemin Email depuis les Réglages (0.44).
 *
 * L'inventaire du 13/08 a établi que l'assistant de configuration email n'a
 * AUCUN chemin par les Réglages : la rubrique Services ne contenait que
 * Images, Transcription vocale, Recherche Web et Extraction automatique. Le
 * testeur l'a redit le 18/08 : « les paramètres de la messagerie devraient,
 * comme tout le reste, se trouver dans paramètres ».
 *
 * Cette section ne DÉPLACE pas l'assistant — il vit dans la vue Email et y
 * reste. Elle donne le chemin : voir ses comptes, et y aller en un clic.
 */
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent, within } from '@testing-library/react';

const apiMock = vi.hoisted(() => ({
  getEmailAuthStatus: vi.fn(),
  listEmailLabels: vi.fn(),
}));
vi.mock('../../services/api/email', () => apiMock);

const fermerReglages = vi.hoisted(() => vi.fn());
vi.mock('../../stores/panelStore', () => ({
  usePanelStore: Object.assign(
    (selecteur: (s: Record<string, unknown>) => unknown) =>
      selecteur({ closeSettings: fermerReglages }),
    { getState: () => ({ closeSettings: fermerReglages }) },
  ),
}));

const allerALaVue = vi.hoisted(() => vi.fn());
vi.mock('../../stores/navigationStore', () => ({
  useNavigationStore: Object.assign(
    (selecteur: (s: Record<string, unknown>) => unknown) =>
      selecteur({ setView: allerALaVue }),
    { getState: () => ({ setView: allerALaVue }) },
  ),
}));

import { EmailAccountsSection } from './EmailAccountsSection';
import { ApiError } from '../../services/api/core';

beforeEach(() => {
  vi.clearAllMocks();
});

describe('La section Comptes email des Réglages', () => {
  it('distingue un compte Outlook enregistré d’un accès révoqué', async () => {
    apiMock.getEmailAuthStatus.mockResolvedValue({
      connected: true,
      accounts: [{ id: 'microsoft-fictif', email: 'camille@example.invalid', provider: 'microsoft' }],
    });
    apiMock.listEmailLabels.mockRejectedValue(new ApiError(401, 'Unauthorized', 'Compte révoqué'));
    render(<EmailAccountsSection />);

    const outlook = within(screen.getByRole('region', { name: 'Outlook' }));
    await outlook.findByText('camille@example.invalid');
    expect(outlook.getByText('Accès à vérifier')).toBeInTheDocument();
    expect(apiMock.listEmailLabels).not.toHaveBeenCalled();
    fireEvent.click(outlook.getByRole('button', { name: 'Vérifier l’accès' }));
    expect(await outlook.findByText('À reconnecter')).toBeInTheDocument();
    expect(apiMock.listEmailLabels).toHaveBeenCalledExactlyOnceWith('microsoft-fictif');
  });

  it('garde le bouton de vérification au clavier et ignore les appuis pendant la lecture', async () => {
    apiMock.getEmailAuthStatus.mockResolvedValue({
      connected: true,
      accounts: [{ id: 'microsoft-fictif', email: 'camille@example.invalid', provider: 'microsoft' }],
    });
    let refuser!: (raison: Error) => void;
    const lecture = new Promise<never>((_resoudre, rejet) => { refuser = rejet; });
    apiMock.listEmailLabels.mockReturnValueOnce(lecture);
    render(<EmailAccountsSection />);

    const outlook = within(screen.getByRole('region', { name: 'Outlook' }));
    const bouton = await outlook.findByRole('button', { name: 'Vérifier l’accès' });
    bouton.focus();
    fireEvent.click(bouton);

    expect(bouton).toHaveFocus();
    expect(bouton).toBeEnabled();
    expect(bouton).toHaveAttribute('aria-disabled', 'true');
    expect(outlook.getByRole('status')).toHaveTextContent('Vérification…');
    fireEvent.click(bouton);
    expect(apiMock.listEmailLabels).toHaveBeenCalledExactlyOnceWith('microsoft-fictif');

    refuser(new ApiError(401, 'Unauthorized', 'Compte révoqué'));
    expect(await outlook.findByText('À reconnecter')).toBeInTheDocument();
    expect(bouton).toHaveFocus();
    expect(bouton).toHaveAttribute('aria-disabled', 'false');
  });

  it('montre les comptes connectés', async () => {
    apiMock.getEmailAuthStatus.mockResolvedValue({
      connected: true,
      accounts: [{ id: '1', email: 'ludo@synoptia.fr', provider: 'gmail' }],
    });

    render(<EmailAccountsSection />);

    await waitFor(() => {
      expect(screen.getByText('ludo@synoptia.fr')).toBeInTheDocument();
    });
  });

  it('dit clairement quand aucun compte n’est connecté', async () => {
    apiMock.getEmailAuthStatus.mockResolvedValue({ connected: false, accounts: [] });

    render(<EmailAccountsSection />);

    await waitFor(() => {
      expect(within(screen.getByRole('region', { name: 'Comptes email' })).getByText(/aucun compte/i)).toBeInTheDocument();
    });
  });

  it('mène à la configuration en un clic, Réglages refermés', async () => {
    apiMock.getEmailAuthStatus.mockResolvedValue({ connected: false, accounts: [] });

    render(<EmailAccountsSection />);
    await waitFor(() => screen.getByTestId('email-accounts-open'));

    fireEvent.click(screen.getByTestId('email-accounts-open'));

    expect(fermerReglages).toHaveBeenCalledOnce();
    expect(allerALaVue).toHaveBeenCalledWith('email');
  });

  it('garde le chemin ouvert même si la liste des comptes échoue', async () => {
    // Le bouton EST la fonctionnalité : un backend grognon ne doit pas le
    // faire disparaître — ce serait recréer l'impasse qu'on corrige.
    apiMock.getEmailAuthStatus.mockRejectedValue(new Error('backend indisponible'));

    render(<EmailAccountsSection />);

    await waitFor(() => {
      expect(screen.getByTestId('email-accounts-open')).toBeInTheDocument();
    });
  });
});
