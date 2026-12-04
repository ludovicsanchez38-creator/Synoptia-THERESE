import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { createChatStorage, migrerCacheChat, activerSauvegardeChat } from './chatPersistence';
import { createDebouncedStorage, __resetPersistenceForTests } from './debouncedStorage';

const poster = vi.fn();
vi.mock('../services/api/core', () => ({ request: (...args: unknown[]) => poster(...args) }));
beforeEach(() => {
  vi.useFakeTimers();
  const donnees = new Map<string, string>();
  Object.defineProperty(window, 'localStorage', { configurable: true, value: {
    getItem: (k: string) => donnees.get(k) ?? null,
    setItem: (k: string, v: string) => donnees.set(k, v),
    removeItem: (k: string) => donnees.delete(k), clear: () => donnees.clear(),
  } });
  poster.mockReset(); __resetPersistenceForTests();
});
afterEach(() => vi.useRealTimers());

it('synchronise le cache hérité avant de le retirer et neutralise son écriture différée', async () => {
  const ancien = createDebouncedStorage(400);
  const valeur = JSON.stringify({ state: { conversations: [{ id: 'conv', title: 'Titre privé', messages: [{ content: 'Fiche privée' }] }] } });
  localStorage.setItem('therese-chat', valeur);
  ancien.setItem('therese-chat', valeur);
  const storage = createChatStorage();
  expect(storage.getItem('therese-chat')).toBe(valeur);
  let acquitter!: () => void;
  poster.mockImplementation(() => new Promise<void>(r => { acquitter = r; }));
  const migration = migrerCacheChat();
  expect(localStorage.getItem('therese-chat')).toBe(valeur);
  acquitter();
  await migration;
  await vi.advanceTimersByTimeAsync(1000);
  expect(localStorage.getItem('therese-chat')).toBeNull();
});

it('garde le cache et autorise une reprise si la base refuse la migration', async () => {
  const valeur = JSON.stringify({ state: { conversations: [{ id: 'conv', messages: [{ content: 'Tour non acquitté' }] }] } });
  localStorage.setItem('therese-chat', valeur);
  poster.mockRejectedValueOnce(new Error('indisponible')).mockResolvedValue({});
  await expect(migrerCacheChat()).rejects.toThrow();
  expect(localStorage.getItem('therese-chat')).toBe(valeur);
  await migrerCacheChat();
  expect(localStorage.getItem('therese-chat')).toBeNull();
});

it('les nouveaux textes sont sauvegardés côté base et jamais dans le navigateur', async () => {
  poster.mockResolvedValue({});
  const storage = createChatStorage();
  activerSauvegardeChat();
  storage.setItem('therese-chat', JSON.stringify({ state: { conversations: [{ id: 'conv', title: 'Privé', messages: [{ content: 'Texte privé' }] }], isStreaming: false } }));
  await vi.advanceTimersByTimeAsync(500);
  expect(poster).toHaveBeenCalledWith('/api/chat/cache-migration', expect.objectContaining({ method: 'POST' }));
  expect(localStorage.getItem('therese-chat')).toBeNull();
});

it('sauvegarde plus de 500 conversations par lots dans leur ordre', async () => {
  const conversations = Array.from({ length: 501 }, (_, i) => ({ id: `fil-${i}`, messages: [] }));
  poster.mockImplementation(async (_route, { body }) => {
    if (JSON.parse(body).conversations.length > 500) throw new Error('Trop de conversations à reprendre');
  });
  const storage = createChatStorage();
  activerSauvegardeChat();
  storage.setItem('therese-chat', JSON.stringify({ state: { conversations, isStreaming: false } }));
  await vi.advanceTimersByTimeAsync(500);

  const lots = poster.mock.calls.map(([, { body }]) => JSON.parse(body).conversations);
  expect(lots.map(lot => lot.length)).toEqual([500, 1]);
  expect(lots.flat()).toEqual(conversations);
});

it('garde le cache hérité jusqu’au dernier lot et peut reprendre après un échec', async () => {
  const conversations = Array.from({ length: 501 }, (_, i) => ({ id: `fil-${i}`, messages: [] }));
  const valeur = JSON.stringify({ state: { conversations } });
  localStorage.setItem('therese-chat', valeur);
  poster.mockResolvedValueOnce({}).mockRejectedValueOnce(new Error('indisponible')).mockResolvedValue({});

  await expect(migrerCacheChat()).rejects.toThrow('indisponible');
  expect(localStorage.getItem('therese-chat')).toBe(valeur);
  await migrerCacheChat();
  expect(localStorage.getItem('therese-chat')).toBeNull();
  expect(poster.mock.calls.map(([, { body }]) => JSON.parse(body).conversations.length)).toEqual([500, 1, 500, 1]);
});

it('sauvegarde l’état plus récent après le dernier lot en cours', async () => {
  let acquitter!: () => void;
  poster.mockImplementationOnce(() => new Promise<void>(r => { acquitter = r; })).mockResolvedValue({});
  const conversations = Array.from({ length: 501 }, (_, i) => ({ id: `fil-${i}`, messages: [] }));
  const storage = createChatStorage();
  activerSauvegardeChat();
  storage.setItem('therese-chat', JSON.stringify({ state: { conversations, isStreaming: false } }));
  await vi.advanceTimersByTimeAsync(500);

  const suite = [...conversations, { id: 'nouveau-fil', messages: [] }];
  storage.setItem('therese-chat', JSON.stringify({ state: { conversations: suite, isStreaming: false } }));
  await vi.advanceTimersByTimeAsync(500);
  expect(poster).toHaveBeenCalledOnce();
  acquitter();
  await vi.advanceTimersByTimeAsync(1000);

  const lots = poster.mock.calls.map(([, { body }]) => JSON.parse(body).conversations);
  expect(lots.map(lot => lot.length)).toEqual([500, 1, 500, 2]);
  expect(lots.slice(2).flat()).toEqual(suite);
});

it('une purge désarme aussi les sauvegardes de textes encore différées', async () => {
  const { discardAllPendingWrites } = await import('./debouncedStorage');
  poster.mockResolvedValue({});
  const storage = createChatStorage();
  activerSauvegardeChat();
  storage.setItem('therese-chat', JSON.stringify({ state: { conversations: [{ id: 'conv', title: 'À purger', messages: [] }], isStreaming: false } }));
  discardAllPendingWrites();
  await vi.advanceTimersByTimeAsync(1000);
  expect(poster).not.toHaveBeenCalled();
});

it('transmet le message du moteur quand un accord bloque la sauvegarde', async () => {
  const { AccordNonEnregistre } = await vi.importActual<typeof import('../services/api/core')>('../services/api/core');
  const message = 'Le profil a changé. Reviens au profil concerné avant de réessayer.';
  const ecoute = vi.fn();
  window.addEventListener('therese:chat-save-error', ecoute);
  poster.mockRejectedValueOnce(new AccordNonEnregistre(message, new Error(message)));
  const storage = createChatStorage();
  activerSauvegardeChat();
  storage.setItem('therese-chat', JSON.stringify({ state: {
    conversations: [{ id: 'conv', messages: [{ content: 'Texte en attente' }] }],
    isStreaming: false,
  } }));

  await vi.advanceTimersByTimeAsync(500);

  expect(ecoute).toHaveBeenCalledOnce();
  expect((ecoute.mock.calls[0][0] as CustomEvent<{ message: string }>).detail)
    .toEqual({ message });
  window.removeEventListener('therese:chat-save-error', ecoute);
});

it('interrompt la reprise du cache hérité quand la persistance est désarmée entre deux lots', async () => {
  const { discardAllPendingWrites } = await import('./debouncedStorage');
  let acquitter!: () => void;
  poster.mockImplementationOnce(() => new Promise<void>(r => { acquitter = r; })).mockResolvedValue({});
  const conversations = Array.from({ length: 501 }, (_, i) => ({ id: `fil-${i}`, messages: [] }));
  localStorage.setItem('therese-chat', JSON.stringify({ state: { conversations } }));

  const reprise = migrerCacheChat();
  const interruption = expect(reprise).rejects.toMatchObject({ name: 'AbortError' });
  discardAllPendingWrites();
  acquitter();

  await interruption;
  expect(poster).toHaveBeenCalledOnce();
});
