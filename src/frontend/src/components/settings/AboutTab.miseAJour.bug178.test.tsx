import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

import { useBackendStore } from '../../hooks/useBackend';
import { checkHealth } from '../../services/api';
import { installLocalStorageStub } from '../../test/localStorage-stub';
import { FournisseurMiseAJour } from '../ui/FournisseurMiseAJour';
import { UpdateBanner } from '../ui/UpdateBanner';
import { AboutTab } from './AboutTab';

const doubles = vi.hoisted(() => ({
  check: vi.fn(),
  getBundleType: vi.fn(),
  invoke: vi.fn(),
  installer: vi.fn(),
  relancer: vi.fn(),
}));
vi.mock('@tauri-apps/api/app', () => ({ getBundleType: doubles.getBundleType }));
vi.mock('@tauri-apps/api/core', () => ({ invoke: doubles.invoke }));
vi.mock('@tauri-apps/plugin-updater', () => ({ check: doubles.check }));
vi.mock('@tauri-apps/plugin-process', () => ({ relaunch: doubles.relancer }));
vi.mock('../../services/api', () => ({ checkHealth: vi.fn() }));
vi.mock('../../services/api/core', () => ({ API_BASE: 'http://moteur-invalide.test' }));

const clePreference = 'therese-auto-update-check';

function miseAJour(version: string) {
  return { available: true, version, downloadAndInstall: doubles.installer };
}

beforeEach(() => {
  vi.resetAllMocks();
  installLocalStorageStub();
  vi.useFakeTimers();
  vi.stubGlobal('__TAURI__', {});
  localStorage.setItem(clePreference, 'true');
  useBackendStore.setState({ version: '0.86.0', status: 'connected', error: null, lastCheck: null });
  doubles.getBundleType.mockResolvedValue('nsis');
  doubles.invoke.mockResolvedValue({ os: 'windows' });
  doubles.check.mockResolvedValue(miseAJour('0.86.1'));
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (!url.startsWith('https://api.github.com/')) throw new TypeError('Moteur simulé arrêté');
    return {
      ok: true,
      json: async () => [{
        tag_name: 'v0.86.2-beta', name: 'Livraison publique', html_url: 'https://exemple.test/versions',
        published_at: '2026-11-30T00:00:00Z', body: '',
        assets: [{
          name: 'therese-0.86.2.exe',
          browser_download_url: 'https://exemple.test/therese-0.86.2.exe',
          size: 1024,
        }],
      }],
    };
  }));
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
});

function afficher() {
  render(
    <FournisseurMiseAJour>
      <UpdateBanner />
      <section aria-label="À propos"><AboutTab /></section>
    </FournisseurMiseAJour>,
  );
  return within(screen.getByRole('region', { name: 'À propos' }));
}

async function verifier() {
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Vérifier les mises à jour' }));
    await vi.dynamicImportSettled();
  });
}

it.each(['nsis', 'msi'])('annonce dans À propos la même version que dans le bandeau pour %s', async (paquet) => {
  doubles.getBundleType.mockResolvedValue(paquet);
  vi.spyOn(navigator, 'platform', 'get').mockReturnValue('Win32');
  const aPropos = afficher();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(5_000);
    await vi.dynamicImportSettled();
  });
  const bandeau = within(screen.getByTestId('update-banner'));
  expect(bandeau.getByRole('button', { name: 'Installer maintenant' })).toBeVisible();
  expect(screen.getByTestId('update-banner')).toHaveTextContent(/0\.86\.1/);

  await verifier();
  expect(aPropos.getByText(/^Nouvelle version disponible/)).toHaveTextContent(/0\.86\.1/);
  expect(aPropos.queryByRole('button', { name: /Télécharger therese/ })).not.toBeInTheDocument();
  expect(fetch).not.toHaveBeenCalled();

  const installerBandeau = bandeau.getByRole('button', { name: 'Installer maintenant' });
  const installerParametres = aPropos.getByRole('button', { name: 'Installer maintenant' });
  await act(async () => {
    fireEvent.click(installerParametres);
    fireEvent.click(installerBandeau);
    await vi.dynamicImportSettled();
  });
  expect(doubles.installer).toHaveBeenCalledTimes(1);
  expect(doubles.invoke.mock.calls.filter(([commande]) => commande === 'prepare_backend_shutdown')).toHaveLength(1);
  expect(bandeau.getByText('Installation de la v0.86.1…')).toBeVisible();
  expect(aPropos.getByText('Installation de la v0.86.1…')).toBeVisible();
  expect(aPropos.queryByRole('button', { name: 'Redémarrer THÉRÈSE' })).not.toBeInTheDocument();
});

it.each([
  ['linux', 'deb'],
  ['macos', 'app'],
])('partage le redémarrage entre le bandeau et les réglages sur %s', async (os, paquet) => {
  localStorage.setItem(clePreference, 'false');
  doubles.getBundleType.mockResolvedValue(paquet);
  doubles.invoke.mockResolvedValue({ os, linux_debian: true });
  let refuserRelance!: (erreur: Error) => void;
  const premiereRelance = new Promise<void>((_resolve, reject) => { refuserRelance = reject; });
  doubles.relancer.mockReturnValueOnce(premiereRelance).mockResolvedValueOnce(undefined);
  const aPropos = afficher();
  await verifier();
  await act(async () => {
    fireEvent.click(aPropos.getByRole('button', { name: 'Installer maintenant' }));
    await vi.dynamicImportSettled();
  });

  const bandeau = within(screen.getByTestId('update-banner'));
  const redemarrerReglages = aPropos.getByRole('button', { name: 'Redémarrer THÉRÈSE' });
  const redemarrerBandeau = bandeau.getByRole('button', { name: 'Redémarrer THÉRÈSE' });
  await act(async () => {
    fireEvent.click(redemarrerReglages);
    fireEvent.click(redemarrerBandeau);
    await vi.advanceTimersByTimeAsync(1_000);
    await vi.dynamicImportSettled();
  });
  expect(doubles.relancer).toHaveBeenCalledTimes(1);
  expect(aPropos.getByRole('status')).toHaveTextContent('Redémarrage de THÉRÈSE');
  expect(redemarrerReglages).toHaveAttribute('aria-disabled', 'true');
  expect(redemarrerBandeau).toHaveAttribute('aria-disabled', 'true');
  expect(aPropos.getByRole('button', { name: 'Vérifier les mises à jour' })).toBeDisabled();

  await act(async () => { refuserRelance(new Error('Relance indisponible')); });
  expect(aPropos.getByRole('status')).toHaveTextContent('Ferme et rouvre THÉRÈSE');
  expect(aPropos.getByRole('button', { name: 'Réessayer' })).toBe(redemarrerReglages);
  await act(async () => {
    fireEvent.click(redemarrerReglages);
    await vi.advanceTimersByTimeAsync(1_000);
    await vi.dynamicImportSettled();
  });
  expect(doubles.relancer).toHaveBeenCalledTimes(2);
  expect(doubles.installer).toHaveBeenCalledTimes(1);
  expect(aPropos.getByRole('status')).toHaveTextContent('Redémarrage de THÉRÈSE');
});

it('vérifie à la demande même si les contrôles automatiques sont désactivés', async () => {
  localStorage.setItem(clePreference, 'false');
  doubles.check.mockResolvedValue(null);
  const aPropos = afficher();
  await act(async () => { await vi.advanceTimersByTimeAsync(5_000); });
  expect(doubles.check).not.toHaveBeenCalled();
  await verifier();
  expect(doubles.check).toHaveBeenCalledTimes(1);
  expect(aPropos.getByRole('status')).toHaveTextContent('THÉRÈSE est à jour');
  expect(screen.queryByTestId('update-banner')).not.toBeInTheDocument();
  expect(fetch).not.toHaveBeenCalled();
});

it.each(['Installer maintenant', 'Vérifier les mises à jour'])(
  'garde le parcours dans À propos si le contrôle périodique retire l’offre sous « %s »', async (action) => {
    doubles.check.mockResolvedValue(null)
      .mockResolvedValueOnce(miseAJour('0.86.1'))
      .mockResolvedValueOnce(miseAJour('0.86.1'));
    const aPropos = afficher();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
      await vi.dynamicImportSettled();
    });
    await verifier();
    const statut = aPropos.getByRole('status');
    const bouton = aPropos.getByRole('button', { name: action });
    act(() => bouton.focus());
    expect(bouton).toHaveFocus();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(6 * 60 * 60 * 1000);
      await vi.dynamicImportSettled();
    });

    expect(aPropos.getByRole('status')).toBe(statut);
    const resultat = aPropos.getByText('THÉRÈSE est à jour');
    expect(action === 'Installer maintenant' ? resultat : bouton).toHaveFocus();
    expect(aPropos.queryByRole('button', { name: 'Installer maintenant' })).not.toBeInTheDocument();
    expect(screen.queryByTestId('update-banner')).not.toBeInTheDocument();
    expect(doubles.check).toHaveBeenCalledTimes(3);
    expect(doubles.installer).not.toHaveBeenCalled();
  },
);

it.each(['bandeau', 'réglages', 'bouton de vérification'])(
  'garde le focus lors du passage au téléchargement manuel puis du retour à l’offre dans %s', async (trajet) => {
    const aPropos = afficher();
    await act(async () => { await vi.advanceTimersByTimeAsync(5_000); });
    await verifier();

    const dansBandeau = trajet === 'bandeau';
    const garderAction = trajet !== 'bouton de vérification';
    const annonce = dansBandeau ? screen.getAllByRole('status')[0] : aPropos.getByRole('status');
    const zone = within(annonce);
    const offre = zone.getByRole('button', { name: 'Installer maintenant' });
    const resultat = offre.parentElement;
    const bouton = aPropos.getByRole('button', { name: 'Vérifier les mises à jour' });
    act(() => (garderAction ? offre : bouton).focus());

    doubles.getBundleType.mockRejectedValueOnce(new Error('Lecture du type indisponible'));
    await act(async () => { await vi.advanceTimersByTimeAsync(6 * 60 * 60 * 1000); });

    const telechargement = zone.getByRole('link', { name: 'Télécharger THÉRÈSE' });
    expect(annonce).toBeInTheDocument();
    expect(telechargement.parentElement).toBe(resultat);
    expect(offre).not.toBeInTheDocument();
    expect(garderAction ? resultat : bouton).toHaveFocus();
    if (garderAction) act(() => telechargement.focus());

    await act(async () => { await vi.advanceTimersByTimeAsync(6 * 60 * 60 * 1000); });

    expect(zone.getByRole('button', { name: 'Installer maintenant' }).parentElement).toBe(resultat);
    expect(telechargement).not.toBeInTheDocument();
    expect(garderAction ? resultat : bouton).toHaveFocus();
    expect(doubles.check).toHaveBeenCalledTimes(3);
    expect(doubles.installer).not.toHaveBeenCalled();
    expect(fetch).not.toHaveBeenCalled();
  },
);

it.each([
  ['à jour', null, 'THÉRÈSE est à jour'],
  ['avec une offre', miseAJour('0.86.1'), 'Nouvelle version disponible : 0.86.1'],
])('annonce le résultat natif %s dans la région déjà présente', async (_cas, resultat, annonce) => {
  localStorage.setItem(clePreference, 'false');
  let repondre!: (valeur: typeof resultat) => void;
  doubles.check.mockReturnValue(new Promise((resolve) => { repondre = resolve; }));
  const aPropos = afficher();
  const statut = aPropos.getByRole('status');
  expect(statut).toBeEmptyDOMElement();
  expect(statut).toHaveAttribute('aria-live', 'polite');

  await verifier();

  expect(aPropos.getByRole('status')).toBe(statut);
  expect(statut).toHaveTextContent('Vérification des mises à jour en cours');

  await act(async () => { repondre(resultat); });

  expect(aPropos.getByRole('status')).toBe(statut);
  expect(statut).toHaveTextContent(annonce);
  expect(statut).not.toHaveTextContent('Vérification des mises à jour en cours');
});

it('partage la requête quand le clic arrive pendant la vérification automatique', async () => {
  let repondre!: (valeur: ReturnType<typeof miseAJour>) => void;
  doubles.check.mockReturnValue(new Promise((resolve) => { repondre = resolve; }));
  const aPropos = afficher();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(5_000);
    await vi.dynamicImportSettled();
  });
  expect(doubles.check).toHaveBeenCalledTimes(1);
  await verifier();
  expect(aPropos.getByRole('button', { name: 'Vérification...' })).toBeDisabled();
  expect(doubles.check).toHaveBeenCalledTimes(1);
  await act(async () => { repondre(miseAJour('0.86.1')); });
  expect(screen.getByTestId('update-banner')).toHaveTextContent('0.86.1');
  expect(aPropos.getByRole('status')).toHaveTextContent('0.86.1');
});

it('indique un échec du service natif et propose la page officielle', async () => {
  doubles.check.mockRejectedValue(new Error('Manifeste indisponible'));
  const aPropos = afficher();
  await verifier();
  expect(aPropos.getByRole('alert')).toHaveTextContent('Manifeste indisponible');
  expect(aPropos.getByRole('link', { name: /Télécharger THÉRÈSE manuellement/ }))
    .toHaveAttribute('href', 'https://synoptia.fr/therese/beta/');
  expect(aPropos.queryByRole('button', { name: 'Installer maintenant' })).not.toBeInTheDocument();
  expect(fetch).not.toHaveBeenCalled();
});

it('garde le parcours clavier de la vérification à la reprise après un refus', async () => {
  localStorage.setItem(clePreference, 'false');
  let refuser!: (raison: Error) => void;
  doubles.check.mockReturnValueOnce(new Promise((_resolve, reject) => { refuser = reject; }));
  const aPropos = afficher();
  const bouton = aPropos.getByRole('button', { name: 'Vérifier les mises à jour' });
  bouton.focus();

  await act(async () => {
    fireEvent.click(bouton, { detail: 0 });
    await vi.dynamicImportSettled();
  });

  expect(bouton).toBeDisabled();
  expect(aPropos.getByRole('heading', { name: 'Mises à jour' })).toHaveFocus();
  expect(aPropos.getByRole('status')).toHaveTextContent('Vérification des mises à jour en cours');

  await act(async () => { refuser(new Error('Manifeste indisponible')); });
  expect(aPropos.getByRole('alert')).toHaveTextContent('Manifeste indisponible');
  expect(bouton).toHaveFocus();

  await verifier();
  expect(doubles.check).toHaveBeenCalledTimes(2);
  expect(aPropos.getByRole('button', { name: 'Installer maintenant' })).toBeVisible();
});

it('indique comment reprendre une vérification qui échoue avec une chaîne Tauri', async () => {
  localStorage.setItem(clePreference, 'false');
  const detailNatif = 'error sending request to https://manifeste.exemple.test/?temoin=fictif';
  doubles.check.mockRejectedValueOnce(detailNatif);
  const aPropos = afficher();

  await verifier();

  const alerte = aPropos.getByRole('alert');
  expect(alerte).toHaveTextContent('Clique sur « Vérifier les mises à jour » pour réessayer.');
  expect(alerte).not.toHaveTextContent(detailNatif);
  expect(aPropos.getByRole('link', { name: 'Télécharger THÉRÈSE manuellement' })).toBeVisible();
  expect(aPropos.queryByRole('button', { name: 'Installer maintenant' })).not.toBeInTheDocument();
  expect(doubles.check).toHaveBeenCalledTimes(1);
  expect(doubles.installer).not.toHaveBeenCalled();
  expect(fetch).not.toHaveBeenCalled();

  await verifier();

  expect(doubles.check).toHaveBeenCalledTimes(2);
  expect(aPropos.queryByRole('alert')).not.toBeInTheDocument();
  expect(aPropos.getByRole('status')).toHaveTextContent('0.86.1');
  expect(aPropos.getByRole('button', { name: 'Installer maintenant' })).toBeEnabled();
  expect(doubles.installer).not.toHaveBeenCalled();
});

it('conserve la consultation des releases pour un paquet sans mise à jour native', async () => {
  doubles.getBundleType.mockResolvedValue('appimage');
  const aPropos = afficher();
  await verifier();
  expect(aPropos.getByText('Nouvelle version disponible : v0.86.2-beta')).toBeVisible();
  expect(doubles.check).not.toHaveBeenCalled();
});

it('demande un nouveau clic si la version proposée change avant l’installation', async () => {
  doubles.check.mockResolvedValueOnce(miseAJour('0.86.1')).mockResolvedValue(miseAJour('0.86.3'));
  const aPropos = afficher();
  await verifier();
  async function installer() {
    await act(async () => {
      fireEvent.click(aPropos.getByRole('button', { name: 'Installer maintenant' }));
      await vi.dynamicImportSettled();
    });
  }

  await installer();
  expect(aPropos.getByText(/^Nouvelle version disponible/)).toHaveTextContent('0.86.3');
  expect(doubles.installer).not.toHaveBeenCalled();
  expect(doubles.invoke).not.toHaveBeenCalledWith('prepare_backend_shutdown');
  await installer();
  expect(doubles.installer).toHaveBeenCalledTimes(1);
  expect(aPropos.getByText('Installation de la v0.86.3…')).toBeVisible();
});

it('guide la reprise après une coupure signalée par le plugin pendant le téléchargement', async () => {
  doubles.getBundleType.mockResolvedValue('deb');
  doubles.invoke.mockResolvedValue({ os: 'linux', linux_debian: true });
  doubles.installer.mockRejectedValueOnce('error decoding response body').mockResolvedValueOnce(undefined);
  const aPropos = afficher();
  await verifier();

  async function installer() {
    await act(async () => {
      fireEvent.click(aPropos.getByRole('button', { name: 'Installer maintenant' }));
      await vi.dynamicImportSettled();
    });
  }

  await installer();

  const message = 'Le téléchargement de la mise à jour a échoué.';
  expect(aPropos.getByRole('status')).toHaveTextContent(message);
  expect(aPropos.getByRole('status')).toHaveTextContent('« Vérifier les mises à jour »');
  expect(screen.getByTestId('update-banner')).toHaveTextContent(message);
  expect(aPropos.queryByRole('button', { name: 'Redémarrer THÉRÈSE' })).not.toBeInTheDocument();
  expect(doubles.invoke).toHaveBeenCalledWith('restart_backend');

  await verifier();
  expect(doubles.installer).toHaveBeenCalledTimes(1);
  await installer();
  expect(doubles.installer).toHaveBeenCalledTimes(2);
  expect(aPropos.getByRole('button', { name: 'Redémarrer THÉRÈSE' })).toBeVisible();
});

it('retrouve l’échec d’installation à la réouverture des réglages, même après avoir fermé le bandeau', async () => {
  localStorage.setItem(clePreference, 'false');
  doubles.installer.mockRejectedValueOnce('error decoding response body');

  function ecran(afficherParametres: boolean) {
    return (
      <FournisseurMiseAJour>
        <UpdateBanner />
        {afficherParametres && <section aria-label="À propos"><AboutTab /></section>}
      </FournisseurMiseAJour>
    );
  }

  const { rerender } = render(ecran(true));
  const aPropos = () => within(screen.getByRole('region', { name: 'À propos' }));
  const message = 'Le téléchargement de la mise à jour a échoué.';
  await verifier();
  await act(async () => {
    fireEvent.click(aPropos().getByRole('button', { name: 'Installer maintenant' }));
    await vi.dynamicImportSettled();
  });
  expect(aPropos().getByRole('status')).toHaveTextContent(message);

  fireEvent.click(screen.getByRole('button', { name: 'Fermer le bandeau de mise à jour' }));
  rerender(ecran(false));
  rerender(ecran(true));

  expect(screen.queryByTestId('update-banner')).not.toBeInTheDocument();
  expect(aPropos().getByRole('status')).toHaveTextContent(message);
  expect(aPropos().getByRole('button', { name: 'Vérifier les mises à jour' })).toBeEnabled();
  expect(doubles.check).toHaveBeenCalledTimes(2);

  doubles.check.mockRejectedValueOnce(new Error('Manifeste indisponible'));
  await verifier();
  expect(aPropos().getByRole('alert')).toHaveTextContent('Manifeste indisponible');
  expect(aPropos().queryByText(message, { exact: false })).not.toBeInTheDocument();

  await verifier();
  expect(aPropos().getByRole('button', { name: 'Installer maintenant' })).toBeEnabled();
  expect(doubles.installer).toHaveBeenCalledTimes(1);
});

it.each(['succès', 'échec'])('permet une nouvelle vérification après la commande de relance (%s)', async (issue) => {
  let terminerRelance!: () => void;
  const relance = new Promise<void>((resolve, reject) => {
    terminerRelance = issue === 'succès' ? resolve : () => reject(new Error('Relance indisponible'));
  });
  doubles.invoke.mockImplementation(async (commande: string) => {
    if (commande === 'restart_backend') await relance;
    return { os: 'windows' };
  });
  doubles.installer.mockRejectedValueOnce('error decoding response body');
  const aPropos = afficher();
  await verifier();

  await act(async () => {
    fireEvent.click(aPropos.getByRole('button', { name: 'Installer maintenant' }));
    await vi.dynamicImportSettled();
  });

  expect(doubles.invoke).toHaveBeenCalledWith('restart_backend');
  const verifierVersion = aPropos.getByRole('button', { name: 'Vérifier les mises à jour' });
  expect(verifierVersion).toBeDisabled();
  expect(aPropos.getByRole('status')).toHaveTextContent('Relance du moteur de THÉRÈSE');
  expect(doubles.check).toHaveBeenCalledTimes(2);

  await act(async () => { terminerRelance(); });
  expect(verifierVersion).toBeEnabled();
  expect(aPropos.getByRole('status')).toHaveTextContent('« Vérifier les mises à jour »');
  await verifier();

  expect(doubles.check).toHaveBeenCalledTimes(3);
  expect(aPropos.getByRole('button', { name: 'Installer maintenant' })).toBeEnabled();
  expect(doubles.installer).toHaveBeenCalledTimes(1);
});

it('annonce le résultat natif même si la lecture du moteur échoue plus tard', async () => {
  useBackendStore.getState().reset();
  let echouer!: (raison: Error) => void;
  vi.mocked(checkHealth).mockReturnValue(new Promise((_resolve, reject) => { echouer = reject; }));
  const aPropos = afficher();
  await verifier();
  expect(aPropos.getByText(/^Nouvelle version disponible/)).toHaveTextContent('0.86.1');
  await act(async () => { echouer(new Error('Moteur arrêté')); });
  expect(aPropos.queryByRole('alert')).not.toBeInTheDocument();
  expect(aPropos.getByRole('button', { name: 'Installer maintenant' })).toBeVisible();
});
