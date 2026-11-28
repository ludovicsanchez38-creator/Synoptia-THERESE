import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushConsentDecisions } from '../../lib/consentSync';
import { request } from '../../services/api/core';
import { updatePurgeSettings } from '../../services/api/rgpd';
import { installLocalStorageStub } from '../../test/localStorage-stub';
import { PrivacyTab } from './PrivacyTab';

vi.mock('./VoiceLocalSection', () => ({ VoiceLocalSection: () => null }));
vi.mock('../../services/api/core', () => ({ request: vi.fn() }));
vi.mock('../../services/api/data', () => ({
  listBackups: vi.fn().mockResolvedValue([]),
}));
vi.mock('../../services/api/rgpd', () => ({
  getPurgeSettings: vi.fn().mockResolvedValue({ enabled: true, months: 36 }),
  updatePurgeSettings: vi.fn(),
}));

const erreurAccord = /Ton accord n’a pas pu être enregistré/;
const section = (nom: string) => within(screen.getByRole('heading', { name: nom }).closest('section')!);

async function refuserUnAccord() {
  vi.mocked(request).mockRejectedValueOnce(new Error('Moteur indisponible.'));
  render(<PrivacyTab />);
  fireEvent.click(await screen.findByRole('button', { name: 'Autoriser le Board cloud' }));
  await screen.findByText(erreurAccord);
}

describe('n-B-049 : enregistrement des consentements cloud', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(request).mockReset();
    vi.mocked(updatePurgeSettings).mockReset();
    installLocalStorageStub();
    localStorage.setItem('therese:data-profile', 'profil de recette');
    vi.mocked(request).mockResolvedValue({});
  });

  it('signale un accord refusé dans la section de l’accord', async () => {
    await refuserUnAccord();

    expect(section('Consentements cloud').getByRole('alert')).toHaveTextContent(erreurAccord);
    expect(section('Purge automatique').queryByRole('alert')).toBeNull();
  });

  it('préserve chaque erreur et rejoue la même décision jusqu’à son acceptation', async () => {
    await refuserUnAccord();
    vi.mocked(updatePurgeSettings).mockRejectedValueOnce(new Error('Réglages de purge indisponibles.'));
    fireEvent.click(screen.getByRole('button', { name: /^Enregistrer$/ }));
    await screen.findByText('Réglages de purge indisponibles.');

    const consentements = section('Consentements cloud');
    const purge = section('Purge automatique');
    const réessayer = consentements.getByRole('button', { name: 'Réessayer l’enregistrement des accords' });
    vi.mocked(request).mockRejectedValueOnce(new Error('Encore indisponible.'));
    await act(async () => { fireEvent.click(réessayer); });
    expect(consentements.getByRole('alert')).toHaveTextContent(erreurAccord);
    expect(réessayer).toBeEnabled();

    await act(async () => { fireEvent.click(réessayer); });
    expect(consentements.queryByRole('alert')).toBeNull();
    expect(purge.getByRole('alert')).toHaveTextContent('Réglages de purge indisponibles.');
    expect(request).toHaveBeenCalledTimes(3);
    const [premierEnvoi, deuxièmeEnvoi, troisièmeEnvoi] = vi.mocked(request).mock.calls;
    expect(premierEnvoi).toEqual(deuxièmeEnvoi);
    expect(premierEnvoi).toEqual(troisièmeEnvoi);
  });

  it('retire l’alerte lorsque la file est enregistrée par un autre geste', async () => {
    await refuserUnAccord();

    await act(async () => { await flushConsentDecisions(); });

    expect(screen.queryByText(erreurAccord)).toBeNull();
    expect(request).toHaveBeenCalledTimes(2);
  });
});
