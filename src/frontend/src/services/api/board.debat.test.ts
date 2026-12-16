import { afterEach, expect, it, vi } from 'vitest';
import { fil, ouverture } from '../../components/prototype/exempleDebat.testUtils';
import { categoriesDebat } from '../../components/prototype/filDebat';
import { apiFetch, request } from './core';
import { arreterDebat, fluxDebat, intervenirDebat, lancerDebat, preparerDebat } from './board';

vi.mock('./core', async original => ({
  ...await original<typeof import('./core')>(), API_BASE: '', apiFetch: vi.fn(), request: vi.fn(),
}));
afterEach(() => vi.clearAllMocks());

it('envoie une préparation, puis seulement la demande, son empreinte et les catégories pour le lancement', async () => {
  const demande = { question: ouverture.sujet, mode: ouverture.mode };
  const carte = { ...ouverture, categories: [...categoriesDebat], empreinte: 'exemple' };
  const id = 'a/b';
  vi.mocked(request).mockResolvedValueOnce(carte).mockResolvedValueOnce({ debat_id: id })
    .mockResolvedValueOnce(fil[38]).mockResolvedValueOnce({ debat_id: id });
  expect(await preparerDebat(demande)).toBe(carte);
  expect(request).toHaveBeenCalledOnce();
  expect(request).toHaveBeenCalledWith('/api/board/debats/preparer', {
    method: 'POST', body: JSON.stringify(demande),
  });
  expect(await lancerDebat(demande, carte)).toEqual({ debat_id: id });
  expect(request).toHaveBeenLastCalledWith('/api/board/debats', {
    method: 'POST', body: JSON.stringify({ demande, empreinte: carte.empreinte, categories: carte.categories }),
  });
  expect(await intervenirDebat(id, 'Et le samedi ?')).toBe(fil[38]);
  expect(request).toHaveBeenLastCalledWith('/api/board/debats/a%2Fb/interventions', {
    method: 'POST', body: JSON.stringify({ texte: 'Et le samedi ?' }),
  });
  await arreterDebat(id);
  expect(request).toHaveBeenLastCalledWith('/api/board/debats/a%2Fb/arret', { method: 'POST' });
});

it('relit les événements depuis le numéro reçu, même si les accents arrivent en plusieurs morceaux', async () => {
  const texte = fil.slice(26).map(e => 'id: ' + e.seq + '\r\ndata: ' + JSON.stringify(e) + '\r\n\r\n').join('');
  const octets = new TextEncoder().encode(texte);
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(new ReadableStream({
    start(controle) {
      for (let i = 0; i < octets.length; i += 17) controle.enqueue(octets.slice(i, i + 17));
      controle.close();
    },
  })));
  const signal = new AbortController().signal;
  const lus = [];
  for await (const e of fluxDebat('a/b', 26, signal)) lus.push(e);
  expect(apiFetch).toHaveBeenCalledWith('/api/board/debats/a%2Fb/flux?apres=26', { signal, timeoutMs: null });
  expect(lus).toEqual(fil.slice(26));
});

it('interrompt la lecture à la première trame illisible pour reprendre sans trou', async () => {
  const corps = 'data: {\n\ndata: ' + JSON.stringify(fil[4]) + '\n\n';
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(corps));
  await expect(fluxDebat('exemple', 3, new AbortController().signal).next()).rejects.toThrow();
});

it('ne transforme pas le refus du moteur en fin normale', async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response('{"detail":"Débat introuvable."}', { status: 404 }));
  await expect(fluxDebat('exemple', 0, new AbortController().signal).next()).rejects.toMatchObject({ status: 404 });
});

it.each([
  [{ code: 'HTTP_ERROR', message: 'Le fil de ce débat est illisible.' }, 'Le fil de ce débat est illisible.'],
  [{ detail: 'Ce débat n’est plus en cours.' }, 'Ce débat n’est plus en cours.'],
  [{ detail: [{}], message: 'Lecture interrompue.' }, 'Lecture interrompue.'],
  [{ message: '   ' }, 'Impossible de relire ce débat.'],
] as const)('conserve le motif lisible d’un refus de lecture du fil, cas %#', async (corps, message) => {
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(JSON.stringify(corps), { status: 409 }));
  await expect(fluxDebat('exemple', 8, new AbortController().signal).next()).rejects.toMatchObject({
    status: 409, message,
  });
  expect(apiFetch).toHaveBeenCalledOnce();
});
