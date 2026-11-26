import { afterEach, expect, it, vi } from 'vitest';

import { uploadProjectFile } from './files';

afterEach(() => vi.unstubAllGlobals());

it('affiche le message de panne d’indexation renvoyé par le dépôt', async () => {
  const message = 'L’indexation est indisponible. Les fichiers déjà déposés restent sur ce poste.';
  vi.stubGlobal('fetch', vi.fn(async () => new Response(
    JSON.stringify({ code: 'HTTP_ERROR', message }),
    { status: 503, headers: { 'Content-Type': 'application/json' } },
  )));

  await expect(uploadProjectFile(new File(['note de recette'], 'note.md'), 'projet'))
    .rejects.toMatchObject({ status: 503, message });
});
