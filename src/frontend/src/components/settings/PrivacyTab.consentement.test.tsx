import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { grantCloudConsent, hasCloudConsent } from '../../lib/consent';
import { CONSENT_OUTBOX_PREFIX, flushConsentDecisions, hasPendingConsentDecisions } from '../../lib/consentSync';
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
  const vue = render(<PrivacyTab />);
  fireEvent.click(await screen.findByRole('button', { name: 'Autoriser le Board cloud' }));
  await screen.findByText(erreurAccord);
  return vue;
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

  it('distingue l’accord de chaque débat de celui d’Avis rapide, même déjà accordé', async () => {
    render(<PrivacyTab />);
    await screen.findByRole('heading', { name: 'Consentements cloud' });
    const accords = section('Consentements cloud');
    expect(accords.getByText(/Avis rapide/)).toHaveTextContent("jusqu'à six appels");
    const debat = accords.getByText(/25 appels/);
    expect(debat).toHaveTextContent(/avis des autres conseillers/);
    expect(debat).toHaveTextContent(/interventions du dirigeant/);
    expect(debat).toHaveTextContent(/chaque débat/);
    fireEvent.click(accords.getByRole('button', { name: 'Autoriser le Board cloud' }));
    expect(hasCloudConsent('llm', 'board')).toBe(true);
    expect(hasCloudConsent('llm', 'board-debat')).toBe(false);
    expect(accords.getByText(/25 appels/)).toBeVisible();
  });
  it('distingue au clavier deux usages chez Gemini et le même usage chez OpenRouter', async () => {
    grantCloudConsent('llm', 'gemini');
    grantCloudConsent('documents', 'gemini');
    grantCloudConsent('llm', 'openrouter');
    await flushConsentDecisions();
    render(<PrivacyTab />);

    const boutons = await screen.findAllByRole('button', { name: 'Révoquer' });
    expect(boutons).toHaveLength(3);
    expect(boutons[0]).toHaveAccessibleDescription(/Messages et contexte.*Google Gemini/);
    expect(boutons[1]).toHaveAccessibleDescription(/Contenu de tes documents.*Google Gemini/);
    expect(boutons[2]).toHaveAccessibleDescription(/Messages et contexte.*OpenRouter/);
  });

  it('garde le clavier sur le titre des accords après chaque retrait, y compris le dernier', async () => {
    grantCloudConsent('llm', 'gemini');
    grantCloudConsent('documents', 'gemini');
    await flushConsentDecisions();
    render(<PrivacyTab />);

    const titre = await screen.findByRole('heading', { name: 'Consentements cloud' });
    const [messages, documents] = screen.getAllByRole('button', { name: 'Révoquer' });
    documents.focus();
    await act(async () => { fireEvent.click(documents); });
    expect(hasCloudConsent('llm', 'gemini')).toBe(true);
    expect(hasCloudConsent('documents', 'gemini')).toBe(false);
    expect(titre).toHaveFocus();

    messages.focus();
    await act(async () => { fireEvent.click(messages); });
    expect(hasCloudConsent('llm', 'gemini')).toBe(false);
    expect(screen.queryByRole('button', { name: 'Révoquer' })).toBeNull();
    expect(titre).toHaveFocus();
  });

  it.each(['documents', 'llm'] as const)(
    'prévient si le retrait %s échoue sur cet appareil et permet de le reprendre au clavier',
    async (purpose) => {
      grantCloudConsent('llm', 'gemini');
      grantCloudConsent('documents', 'gemini');
      await flushConsentDecisions();
      vi.mocked(request).mockClear();
      render(<PrivacyTab />);
      const [messages, documents] = await screen.findAllByRole('button', { name: 'Révoquer' });
      const bouton = purpose === 'documents' ? documents : messages;
      const autre = purpose === 'documents' ? 'llm' : 'documents';
      const ecrire = vi.mocked(localStorage.setItem).getMockImplementation()!;
      bouton.focus();
      vi.mocked(localStorage.setItem).withImplementation((cle, valeur) => {
        if (cle.startsWith(CONSENT_OUTBOX_PREFIX) && !cle.endsWith(':revision')) {
          throw new DOMException('Stockage plein', 'QuotaExceededError');
        }
        ecrire(cle, valeur);
      }, () => { fireEvent.click(bouton); });

      expect(hasCloudConsent(purpose, 'gemini')).toBe(true);
      expect(hasCloudConsent(autre, 'gemini')).toBe(true);
      expect(hasPendingConsentDecisions()).toBe(false);
      expect(request).not.toHaveBeenCalled();
      expect(bouton).toHaveFocus();
      const ligne = within(bouton.closest('li')!);
      expect(ligne.getByRole('alert')).toHaveTextContent(/accord reste actif/);
      expect(ligne.getByRole('alert')).toHaveTextContent('Révoquer');

      await act(async () => { fireEvent.click(bouton); });
      expect(hasCloudConsent(purpose, 'gemini')).toBe(false);
      expect(hasCloudConsent(autre, 'gemini')).toBe(true);
      expect(request).toHaveBeenCalledTimes(1);
      expect(JSON.parse(vi.mocked(request).mock.calls[0][1]!.body as string)).toMatchObject({
        purpose, provider: 'gemini', granted: false,
      });
      expect(section('Consentements cloud').queryByRole('alert')).toBeNull();
      expect(screen.getByRole('heading', { name: 'Consentements cloud' })).toHaveFocus();
    },
  );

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

  it('retrouve une décision refusée en revenant aux consentements', async () => {
    const vue = await refuserUnAccord();
    vue.unmount();
    localStorage.setItem('therese:data-profile', 'autre profil');
    const autreProfil = render(<PrivacyTab />);
    await screen.findByRole('heading', { name: 'Consentements cloud' });
    expect(section('Consentements cloud').queryByRole('status')).toBeNull();
    autreProfil.unmount();
    localStorage.setItem('therese:data-profile', 'profil de recette');
    const retour = render(<PrivacyTab />);
    await screen.findByRole('heading', { name: 'Consentements cloud' });

    const consentements = section('Consentements cloud');
    expect(consentements.getByRole('status')).toHaveTextContent('Des décisions de consentement restent à enregistrer.');
    expect(request).toHaveBeenCalledTimes(1);
    const réessayer = consentements.getByRole('button', { name: 'Réessayer l’enregistrement des accords' });
    await act(async () => { fireEvent.click(réessayer); });

    expect(request).toHaveBeenCalledTimes(2);
    expect(vi.mocked(request).mock.calls[1]).toEqual(vi.mocked(request).mock.calls[0]);
    expect(consentements.queryByRole('status')).toBeNull();
    retour.unmount();
    render(<PrivacyTab />);
    await screen.findByRole('heading', { name: 'Consentements cloud' });
    expect(section('Consentements cloud').queryByRole('status')).toBeNull();
  });

  it('affiche une décision en cours sans annoncer un échec et réutilise l’envoi', async () => {
    let confirmer!: (réponse: unknown) => void;
    vi.mocked(request).mockImplementationOnce(() => new Promise(resolve => { confirmer = resolve; }));
    const vue = render(<PrivacyTab />);
    fireEvent.click(await screen.findByRole('button', { name: 'Autoriser le Board cloud' }));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(1));
    vue.unmount();
    render(<PrivacyTab />);

    try {
      await screen.findByRole('heading', { name: 'Consentements cloud' });
      const consentements = section('Consentements cloud');
      expect(consentements.getByRole('status')).toHaveTextContent('Des décisions de consentement restent à enregistrer.');
      expect(consentements.queryByRole('alert')).toBeNull();
      fireEvent.click(consentements.getByRole('button', { name: 'Réessayer l’enregistrement des accords' }));
    } finally {
      await act(async () => { confirmer({}); });
    }

    expect(request).toHaveBeenCalledTimes(1);
    expect(section('Consentements cloud').queryByRole('status')).toBeNull();
  });

  it('signale le refus d’une reprise automatique après le retour', async () => {
    const vue = await refuserUnAccord();
    vue.unmount();
    render(<PrivacyTab />);
    await screen.findByRole('heading', { name: 'Consentements cloud' });
    const consentements = section('Consentements cloud');
    expect(consentements.getByRole('status')).toHaveTextContent('Des décisions de consentement restent à enregistrer.');

    vi.mocked(request).mockRejectedValueOnce(new Error('Reprise automatique refusée.'));
    vi.mocked(updatePurgeSettings).mockImplementationOnce(async () => {
      await flushConsentDecisions();
      return { enabled: true, months: 36 };
    });
    fireEvent.click(screen.getByRole('button', { name: /^Enregistrer$/ }));
    expect(await section('Purge automatique').findByRole('alert')).toHaveTextContent('Reprise automatique refusée.');

    expect(consentements.getByRole('alert')).toHaveTextContent(erreurAccord);
    expect(consentements.queryByRole('status')).toBeNull();
    expect(vi.mocked(request).mock.calls[1]).toEqual(vi.mocked(request).mock.calls[0]);
  });
});
