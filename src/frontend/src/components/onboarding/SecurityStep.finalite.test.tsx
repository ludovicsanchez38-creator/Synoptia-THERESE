/**
 * B-016 — la mise en route n'annonce que ce que la finalité couvre.
 *
 * `consent.ts` écrit la règle noir sur blanc : envoyer le contenu d'un
 * document au fournisseur est une finalité DISTINCTE d'une conversation.
 * L'écran de sécurité promettait pourtant « mes messages, pièces jointes
 * sélectionnées et contexte utile » et enregistrait ces catégories sous la
 * finalité `llm`, qui ne couvre pas les documents.
 *
 * Deux conséquences, visibles dans le journal réel : l'utilisateur croit avoir
 * consenti pour ses pièces jointes alors que l'enregistrement les exclut, et
 * le composeur lui redemandera son accord sous `documents` à la première
 * pièce jointe.
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { SecurityStep } from './SecurityStep';

/** L'information sur les lectures ne remplace pas l'accord documents distinct. */
const ACCORD_DOCUMENTS_DISTINCT = /fichiers \(avec ton accord « documents » pour leur contenu\)/;

function consentementEnregistre(): string {
  const appels = vi.mocked(localStorage.setItem).mock.calls.filter(
    ([cle]) => cle === 'therese-cloud-consent',
  );
  expect(appels.length).toBe(1);
  return String(appels[0][1]);
}

describe('SecurityStep — le consentement de mise en route reste dans sa finalité', () => {
  beforeEach(() => vi.clearAllMocks());

  it('annonce les lectures utiles et précise l’accord distinct pour les fichiers', () => {
    render(<SecurityStep provider="mistral" onNext={vi.fn()} onBack={vi.fn()} />);

    const consentement = screen.getByRole('checkbox').closest('label');
    expect(consentement).not.toBeNull();
    expect(consentement?.textContent ?? '').toContain('Ce qui demande un autre accord, la première fois : le contenu de tes documents, tes fiches mémoire, ta voix, les images.');
  });

  it('n’enregistre sous « llm » aucune catégorie qui relève de « documents »', () => {
    render(<SecurityStep provider="mistral" onNext={vi.fn()} onBack={vi.fn()} />);

    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByTestId('onboarding-next-btn'));

    const enregistre = consentementEnregistre();
    expect(enregistre).toContain('"llm:mistral"');
    const grants = JSON.parse(enregistre).grants;
    expect(Object.keys(grants)).toEqual(['llm:mistral']);
    const grant = grants['llm:mistral'];
    expect(grant.purpose).toBe('llm');
    const mentionsDocumentaires = (grant.dataCategories as string[]).filter(c => /document|fichier/i.test(c));
    expect(mentionsDocumentaires).toEqual([expect.stringMatching(ACCORD_DOCUMENTS_DISTINCT)]);
  });
});
