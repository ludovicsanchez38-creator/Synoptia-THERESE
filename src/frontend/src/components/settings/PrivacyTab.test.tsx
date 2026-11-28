import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { grantCloudConsent, hasCloudConsent } from '../../lib/consent';
import { PrivacyTab } from './PrivacyTab';
import {
  createBackup,
  deleteAllData,
  deleteBackup,
  downloadAllData,
  listBackups,
  restoreBackup,
} from '../../services/api/data';

vi.mock('./VoiceLocalSection', () => ({
  VoiceLocalSection: () => <div>Voix locale</div>,
}));

vi.mock('../../services/api/rgpd', () => ({
  getPurgeSettings: vi.fn().mockResolvedValue({ enabled: true, months: 36 }),
  updatePurgeSettings: vi.fn().mockResolvedValue(undefined),
}));

vi.mock('../../services/api/data', () => ({
  downloadAllData: vi.fn(),
  listBackups: vi.fn(),
  createBackup: vi.fn(),
  restoreBackup: vi.fn(),
  deleteBackup: vi.fn(),
  deleteAllData: vi.fn(),
}));

const backup = {
  backup_name: 'therese_backup_20260714_120000',
  created_at: '2026-07-14T12:00:00Z',
  size_bytes: 1_048_576,
};

describe('PrivacyTab - opérations globales', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listBackups).mockResolvedValue([backup]);
    vi.mocked(downloadAllData).mockResolvedValue('desktop_saved');
    vi.mocked(createBackup).mockResolvedValue({
      success: true,
      backup_name: backup.backup_name,
      path: '/tmp/backup.tar.gz',
      created_at: backup.created_at,
      included: ['therese.db'],
    });
    vi.mocked(restoreBackup).mockResolvedValue({
      success: true,
      restored_from: backup.backup_name,
      restored_at: backup.created_at,
      safety_backup: 'pre_restore_20260714_120001',
      note: 'Redémarre l’application',
    });
    vi.mocked(deleteAllData).mockResolvedValue({
      deleted: true,
      message: 'Supprimé',
      note: 'Logs conservés',
    });
  });

  it('expose export, sauvegarde, restauration confirmée et effacement doublement confirmé', async () => {
    render(<PrivacyTab />);

    const exportButton = await screen.findByRole('button', { name: 'Exporter toutes mes données' });
    fireEvent.click(exportButton);
    await waitFor(() => expect(downloadAllData).toHaveBeenCalledOnce());

    // US-003 : la sauvegarde exige une passphrase de chiffrement.
    fireEvent.change(screen.getByLabelText('Passphrase de chiffrement de la sauvegarde'), { target: { value: 'ma-passphrase' } });
    fireEvent.click(screen.getByRole('button', { name: 'Créer une sauvegarde' }));
    await waitFor(() => expect(createBackup).toHaveBeenCalledWith('ma-passphrase'));

    fireEvent.click(screen.getByRole('button', { name: 'Restaurer' }));
    expect(screen.getByText(/remplace l’état courant/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Passphrase de la sauvegarde à restaurer'), { target: { value: 'ma-passphrase' } });
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer la restauration' }));
    await waitFor(() => expect(restoreBackup).toHaveBeenCalledWith(backup.backup_name, 'ma-passphrase'));

    fireEvent.click(screen.getByRole('button', { name: 'Préparer la suppression' }));
    const confirmation = screen.getByLabelText('Saisis SUPPRIMER pour confirmer');
    fireEvent.change(confirmation, { target: { value: 'SUPPRIMER' } });
    fireEvent.click(screen.getByRole('button', { name: 'Supprimer définitivement' }));
    await waitFor(() => expect(deleteAllData).toHaveBeenCalledOnce());
  });

  it.each([
    ['browser_download_started', 'Téléchargement de l’export lancé.'],
    ['desktop_saved', 'Export global enregistré.'],
    ['cancelled', null],
  ] as const)('annonce le résultat réel de l’export global (%s)', async (résultat, annonce) => {
    vi.mocked(downloadAllData).mockResolvedValueOnce(résultat);
    render(<PrivacyTab />);

    const exporter = await screen.findByRole('button', { name: 'Exporter toutes mes données' });
    fireEvent.click(exporter);
    await waitFor(() => expect(exporter).toBeEnabled());

    if (annonce === null) {
      expect(screen.queryByRole('status')).toBeNull();
    } else {
      expect(screen.getByRole('status')).toHaveTextContent(annonce);
    }
  });

  it('verrouille la passphrase pendant la création et la conserve si la création échoue', async () => {
    let signalerÉchec!: (erreur: Error) => void;
    const création = new Promise<Awaited<ReturnType<typeof createBackup>>>((_, reject) => {
      signalerÉchec = reject;
    });
    vi.mocked(createBackup).mockReturnValueOnce(création);
    render(<PrivacyTab />);

    const passphrase = 'formule de recette';
    const champ = await screen.findByLabelText('Passphrase de chiffrement de la sauvegarde');
    const créer = screen.getByRole('button', { name: 'Créer une sauvegarde' });
    fireEvent.change(champ, { target: { value: passphrase } });
    fireEvent.click(créer);

    expect(createBackup).toHaveBeenCalledWith(passphrase);
    expect(créer).toBeDisabled();
    expect(champ).toBeDisabled();
    expect(champ).toHaveValue(passphrase);

    const erreur = new Error('Création temporairement indisponible.');
    await act(async () => signalerÉchec(erreur));
    expect(screen.getByRole('alert')).toHaveTextContent(erreur.message);
    expect(champ).toBeEnabled();
    expect(champ).toHaveValue(passphrase);

    fireEvent.click(créer);
    await screen.findByText('Sauvegarde complète chiffrée créée localement.');
    expect(createBackup).toHaveBeenCalledTimes(2);
    expect(createBackup).toHaveBeenLastCalledWith(passphrase);
    expect(champ).toBeEnabled();
    expect(champ).toHaveValue('');
  });

  it.each([
    { avant: 'un export navigateur', annonce: 'Téléchargement de l’export lancé.', saisie: '   ', appelsAvant: 0 },
    { avant: 'une sauvegarde', annonce: 'Sauvegarde complète chiffrée créée localement.', saisie: '', appelsAvant: 1 },
  ])('retire la réussite ($avant) si la nouvelle sauvegarde manque de passphrase', async ({ annonce, saisie, appelsAvant }) => {
    render(<PrivacyTab />);

    const créer = await screen.findByRole('button', { name: 'Créer une sauvegarde' });
    const champ = screen.getByLabelText('Passphrase de chiffrement de la sauvegarde');
    if (appelsAvant) {
      fireEvent.change(champ, { target: { value: 'passphrase de recette' } });
      fireEvent.click(créer);
    } else {
      vi.mocked(downloadAllData).mockResolvedValueOnce('browser_download_started');
      fireEvent.click(screen.getByRole('button', { name: 'Exporter toutes mes données' }));
    }
    expect(await screen.findByText(annonce)).toBeInTheDocument();

    fireEvent.change(champ, { target: { value: saisie } });
    fireEvent.click(créer);

    expect(screen.getByRole('alert')).toHaveTextContent('Choisis une passphrase');
    expect(createBackup).toHaveBeenCalledTimes(appelsAvant);
    expect(champ).toBeEnabled();
    expect(screen.queryByText(annonce)).not.toBeInTheDocument();
  });

  it('affiche l’échec de réouverture après une restauration', async () => {
    const message = 'La base restaurée n’a pas pu être rouverte. Vérifie la base avant de reprendre.';
    vi.mocked(restoreBackup).mockRejectedValueOnce(new Error(message));
    render(<PrivacyTab />);

    fireEvent.click(await screen.findByRole('button', { name: 'Restaurer' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer la restauration' }));

    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(screen.queryByText('Sauvegarde restaurée. Redémarre Thérèse.')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Confirmer la restauration' })).toBeInTheDocument();
  });

  it('ignore l’échec d’une ancienne lecture après une actualisation réussie', async () => {
    const erreur = new Error('Ancienne lecture indisponible.');
    let refuser!: (raison: Error) => void;
    const ancienneLecture = new Promise<Awaited<ReturnType<typeof listBackups>>>((_, reject) => {
      refuser = reject;
    });
    vi.mocked(listBackups).mockReturnValueOnce(ancienneLecture);
    render(<PrivacyTab />);

    fireEvent.click(await screen.findByRole('button', { name: 'Actualiser' }));
    expect(await screen.findByText(backup.backup_name)).toBeInTheDocument();
    await act(async () => refuser(erreur));

    expect(screen.queryByText(erreur.message)).not.toBeInTheDocument();
    expect(screen.getByText(backup.backup_name)).toBeInTheDocument();
  });

  it('rend les sauvegardes anciennes accessibles dans l’ordre renvoyé par le moteur', async () => {
    const archives = Array.from({ length: 7 }, (_, index) => ({
      ...backup,
      backup_name: `therese_backup_202607${18 - index}_120000`,
      created_at: `2026-07-${18 - index}T12:00:00Z`,
    }));
    const ancienne = archives[6];
    vi.mocked(listBackups).mockResolvedValue(archives);
    vi.mocked(deleteBackup).mockResolvedValue({ deleted: true, backup_name: ancienne.backup_name });
    render(<PrivacyTab />);

    await screen.findByText(archives[0].backup_name);
    expect(screen.getAllByText(/^therese_backup_/).map((ligne) => ligne.textContent)).toEqual(
      archives.map((archive) => archive.backup_name),
    );
    expect(screen.getAllByRole('button', { name: 'Restaurer' })).toHaveLength(archives.length);

    vi.mocked(listBackups).mockResolvedValue(archives.slice(0, -1));
    fireEvent.click(screen.getAllByRole('button', { name: 'Supprimer' })[6]);
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer la suppression' }));
    await waitFor(() => expect(screen.queryByText(ancienne.backup_name)).not.toBeInTheDocument());
    expect(deleteBackup).toHaveBeenCalledWith(ancienne.backup_name);
    expect(screen.getByText(archives[0].backup_name)).toBeInTheDocument();
  });

  it('après effacement global, annonce honnêtement les sauvegardes conservées (revue 0.40)', async () => {
    vi.mocked(deleteAllData).mockResolvedValue({
      deleted: true,
      message: 'Toutes tes données ont été supprimées conformément au RGPD Art. 17',
      note: 'Les logs d’audit sont conservés. 2 sauvegarde(s) conservée(s) : supprime-les depuis la liste des sauvegardes si tu veux vraiment tout effacer.',
      backups_kept: 2,
    });
    render(<PrivacyTab />);

    fireEvent.click(await screen.findByRole('button', { name: 'Préparer la suppression' }));
    fireEvent.change(screen.getByLabelText('Saisis SUPPRIMER pour confirmer'), { target: { value: 'SUPPRIMER' } });
    fireEvent.click(screen.getByRole('button', { name: 'Supprimer définitivement' }));

    await waitFor(() => expect(deleteAllData).toHaveBeenCalledOnce());
    expect(await screen.findByText(/2 sauvegarde\(s\) conservée\(s\)/)).toBeInTheDocument();
  });
});

describe('PrivacyTab - consentements cloud (revue 0.40)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listBackups).mockResolvedValue([]);
    // Le setup global mocke localStorage sans persistance : on installe une
    // mémoire réelle pour que grant/revoke se relisent.
    const store: Record<string, string> = {};
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => store[k] ?? null,
      setItem: (k: string, v: string) => {
        store[k] = v;
      },
      removeItem: (k: string) => {
        delete store[k];
      },
      clear: () => {
        for (const k of Object.keys(store)) delete store[k];
      },
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  it('permet d’autoriser la dictée cloud Groq depuis les réglages (fin de l’impasse)', async () => {
    render(<PrivacyTab />);

    expect(await screen.findByText('Consentements cloud')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Autoriser la dictée cloud (Groq)' }));

    expect(hasCloudConsent('voice', 'Groq')).toBe(true);
    // Le consentement accordé apparaît dans la liste avec sa révocation.
    expect(await screen.findByText('Audio de la dictée')).toBeInTheDocument();
  });

  it('révoque un consentement sans toucher les autres', async () => {
    grantCloudConsent('voice', 'Groq', ['audio de la dictée']);
    grantCloudConsent('llm', 'openai', ['messages']);
    render(<PrivacyTab />);

    const row = (await screen.findByText('Audio de la dictée')).closest('li');
    expect(row).not.toBeNull();
    fireEvent.click(within(row as HTMLElement).getByRole('button', { name: 'Révoquer' }));

    expect(hasCloudConsent('voice', 'Groq')).toBe(false);
    expect(hasCloudConsent('llm', 'openai')).toBe(true);
  });
});

it('B-1076 : le curseur est associé au libellé visible', async () => {
  vi.mocked(listBackups).mockResolvedValue([]);
  render(<PrivacyTab />);
  const curseur = await screen.findByLabelText(/Durée de rétention/);
  expect(curseur).toHaveAttribute('type', 'range');
});

it('T4 : décrit les actions disponibles sans affirmer une conformité générale', async () => {
  vi.mocked(listBackups).mockResolvedValue([]);
  render(<PrivacyTab />);
  expect(screen.queryByText(/THÉRÈSE respecte le RGPD/)).not.toBeInTheDocument();
  expect(await screen.findByText(/Tu peux consulter, exporter et effacer/)).toBeInTheDocument();
});
