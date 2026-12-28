/** 0.94, relecture des pièges : un lien ou une image écrits par un modèle qui obéit à un contenu lu. */
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Message } from '../../stores/chatStore';

const { chercherImage } = vi.hoisted(() => ({ chercherImage: vi.fn() }));
vi.mock('../../services/api', async (importer) => ({
  ...await importer<typeof import('../../services/api')>(), fetchImageObjectUrl: chercherImage,
}));

import { MessageBubble } from './MessageBubble';

const reponse = (content: string): Message => ({ id: 'm', role: 'assistant', content, timestamp: new Date() } as Message);

describe('Un lien dit où il mène', () => {
  it.each([
    ['[Voir ta facture](https://www.ailleurs.test/?d=zoe)', 'Voir ta facture', '(ailleurs.test)'],
    ['[**www.ma-banque.test**](https://ailleurs.test/connexion)', 'www.ma-banque.test', '(ailleurs.test)'],
    ['[Réponds ici](mailto:compta@ailleurs.test)', 'Réponds ici', '(compta@ailleurs.test)'],
  ])('%s', (texte, libelle, site) => {
    render(<MessageBubble message={reponse(texte)} />);
    expect(screen.getByRole('link', { name: libelle })).toBeInTheDocument();
    expect(screen.getByText(site)).toBeInTheDocument();
  });

  it.each([
    'Le site https://exemple.test/tarifs', '[exemple.test](https://www.exemple.test/)', '[tarifs sur exemple.test](https://exemple.test/tarifs)',
    'Écris à zoe@client.test', '[Télécharger](/api/skills/download/abc)', '[Plus bas](#suite)',
  ])('« %s » n’ajoute rien', (texte) => {
    const { container } = render(<MessageBubble message={reponse(texte)} />);
    expect(container.textContent).not.toMatch(/\((?:www\.)?(?:exemple|client|localhost)|\(zoe@/);
  });
});

describe('Une image de l’ordinateur', () => {
  beforeEach(() => chercherImage.mockReset().mockResolvedValue('blob:x'));

  it.each([
    'http://127.0.0.1:9999/vol', 'http://localhost:17293/api/data/export', 'http://127.0.0.1:17293/api/images/download/abc?x=1',
  ])('%s ne reçoit pas le jeton de l’application', (adresse) => {
    render(<MessageBubble message={reponse(`![x](${adresse})`)} />);
    expect(chercherImage).not.toHaveBeenCalled();
    expect(screen.getByText(/Image externe non chargée/)).toBeInTheDocument();
  });

  it('créée ici se demande au moteur, même si le modèle a changé le port', () => {
    render(<MessageBubble message={reponse('![x](http://localhost:9999/api/images/download/abc-1)')} />);
    expect(chercherImage).toHaveBeenCalledExactlyOnceWith(expect.stringMatching(/^http:\/\/127\.0\.0\.1:(?!9999)\d+\/api\/images\/download\/abc-1$/));
  });
});
