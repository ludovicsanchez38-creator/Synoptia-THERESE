import { installLocalStorageStub } from '../test/localStorage-stub';
import { beforeEach, expect, it, vi } from 'vitest';
const request = vi.hoisted(() => vi.fn());
vi.mock('../services/api/core', () => ({ request }));
import { CONSENT_OUTBOX_PREFIX, flushConsentDecisions, hasPendingConsentDecisions, synchroniserConsentements } from './consentSync';
import { CLOUD_CONSENT_KEY, MEMORY_CARDS_CATEGORY, grantCloudConsent, hasCloudConsent, revokeCloudConsent } from './consent';

beforeEach(async () => {
  request.mockResolvedValue({ grants: [] });
  await flushConsentDecisions();
  installLocalStorageStub();
  localStorage.setItem('therese:data-profile', '/profils/test');
  request.mockClear();
});

it('transmet au moteur les accords et retraits avec la version du texte', async () => {
  grantCloudConsent('documents', 'OpenAI', ['documents']);
  await flushConsentDecisions();
  revokeCloudConsent('documents', 'OpenAI');
  await flushConsentDecisions();
  const decisions = request.mock.calls.map(([, options]) => JSON.parse(options.body));
  expect(decisions.map(d => d.granted)).toEqual([true, false]);
  expect(decisions.every(d => d.provider === 'openai' && d.text_version === '3' && d.occurred_at && d.event_id)).toBe(true);
});

it('reprend la date v2 et remplace le cache par les décisions du moteur', async () => {
  const old = { purpose: 'llm', provider: 'openai', timestamp: '2026-01-01T12:00:00Z' };
  localStorage.setItem(CLOUD_CONSENT_KEY, JSON.stringify({ version: '2', grants: { 'llm:openai': old } }));
  await synchroniserConsentements();
  expect(JSON.parse(request.mock.calls[0][1].body).grants).toEqual([old]);
  expect(hasCloudConsent('llm', 'openai')).toBe(false);
});

it('conserve une décision non enregistrée et refuse de laisser passer un envoi', async () => {
  request.mockRejectedValue(new Error('Moteur indisponible'));
  grantCloudConsent('llm', 'openai');
  await expect(flushConsentDecisions()).rejects.toThrow('Moteur indisponible');
  request.mockResolvedValue({ grants: [] });
  await flushConsentDecisions();
  expect(request).toHaveBeenCalledTimes(2);
  const ids = request.mock.calls.map(([, options]) => JSON.parse(options.body).event_id);
  expect(ids[0]).toBe(ids[1]);
});

it.each(['gemini', 'grok', 'openrouter'])(
  'ne garde aucun accord pour %s si la décision ne peut pas être mise en attente',
  async (provider) => {
    const anciens = ['openai', 'anthropic', 'synthetic', 'mistral', 'board'];
    for (const service of anciens) grantCloudConsent('llm', service);
    await flushConsentDecisions();
    request.mockClear();
    const ecrire = vi.mocked(localStorage.setItem).getMockImplementation()!;
    vi.mocked(localStorage.setItem).mockImplementation((cle, valeur) => {
      if (cle.startsWith(CONSENT_OUTBOX_PREFIX) && !cle.endsWith(':revision')) {
        throw new DOMException('Stockage plein', 'QuotaExceededError');
      }
      ecrire(cle, valeur);
    });
    expect(() => grantCloudConsent('llm', provider)).toThrow('Stockage plein');
    expect(hasCloudConsent('llm', provider)).toBe(false);
    expect(hasPendingConsentDecisions()).toBe(false);
    expect(request).not.toHaveBeenCalled();
    for (const service of anciens) expect(hasCloudConsent('llm', service)).toBe(true);

    vi.mocked(localStorage.setItem).mockImplementation(ecrire);
    grantCloudConsent('llm', provider);
    await flushConsentDecisions();
    expect(hasCloudConsent('llm', provider)).toBe(true);
    expect(request).toHaveBeenCalledTimes(1);
    expect(JSON.parse(request.mock.calls[0][1].body)).toMatchObject({ purpose: 'llm', provider, granted: true });
  },
);

it('conserve la portée de l’accord existant si la révision ne peut pas être inscrite', async () => {
  grantCloudConsent('llm', 'gemini', ['messages']);
  await flushConsentDecisions();
  request.mockClear();
  const ecrire = vi.mocked(localStorage.setItem).getMockImplementation()!;
  vi.mocked(localStorage.setItem).mockImplementation((cle, valeur) => {
    if (cle.endsWith(':revision')) throw new DOMException('Stockage plein', 'QuotaExceededError');
    ecrire(cle, valeur);
  });
  expect(() => grantCloudConsent('llm', 'gemini', ['messages', MEMORY_CARDS_CATEGORY])).toThrow('Stockage plein');
  expect(hasPendingConsentDecisions()).toBe(false);
  expect(hasCloudConsent('llm', 'gemini', ['messages'])).toBe(true);
  expect(hasCloudConsent('llm', 'gemini', [MEMORY_CARDS_CATEGORY])).toBe(false);
  await flushConsentDecisions();
  expect(request).not.toHaveBeenCalled();
});

it('si le cache refuse l’accord, seule la décision antérieure reste à transmettre', async () => {
  request.mockRejectedValue(new Error('Hors ligne'));
  revokeCloudConsent('llm', 'mistral');
  await expect(flushConsentDecisions()).rejects.toThrow('Hors ligne');
  const retrait = request.mock.calls[0];
  const ecrire = vi.mocked(localStorage.setItem).getMockImplementation()!;
  vi.mocked(localStorage.setItem).withImplementation((cle, valeur) => {
    if (cle === CLOUD_CONSENT_KEY) throw new DOMException('Stockage plein', 'QuotaExceededError');
    ecrire(cle, valeur);
  }, () => {
    expect(() => grantCloudConsent('llm', 'grok')).toThrow('Stockage plein');
  });
  expect(hasCloudConsent('llm', 'grok')).toBe(false);
  request.mockResolvedValue({ grants: [] });
  await flushConsentDecisions();
  expect(request.mock.calls).toEqual([retrait, retrait]);
});
