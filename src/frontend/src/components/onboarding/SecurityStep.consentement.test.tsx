/** B-242. Préserver les espaces autour du fournisseur dans le texte effectivement lu. */
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { SecurityStep } from './SecurityStep';

function texteDuConsentement(): string {
  const consentement = screen.getByRole('checkbox').closest('label');
  expect(consentement).not.toBeNull();
  return consentement?.textContent ?? '';
}

describe('SecurityStep — le consentement isole le nom du fournisseur', () => {
  beforeEach(() => vi.clearAllMocks());

  it('sépare le nom de Mistral de la suite du texte', () => {
    render(<SecurityStep provider="mistral" onNext={vi.fn()} onBack={vi.fn()} />);

    const texte = texteDuConsentement();
    expect(texte).not.toMatch(/Mistralpour/);
    expect(texte).toContain("J'accepte que THÉRÈSE envoie mes demandes à Mistral Ce qui part avec chaque message");
    expect(screen.getByRole('checkbox')).toHaveAccessibleName("J'accepte que THÉRÈSE envoie mes demandes à Mistral");
    expect(screen.getByRole('checkbox')).toHaveAccessibleDescription(/^Ce qui part avec chaque message : ta demande,/);
  });

  it('donne à la case le nom du choix et décrit à part les données transmises', () => {
    render(<SecurityStep provider="mistral" onNext={vi.fn()} onBack={vi.fn()} />);
    const consentement = screen.getByRole('checkbox');
    expect(consentement).toHaveAccessibleName("J'accepte que THÉRÈSE envoie mes demandes à Mistral");
    expect(consentement).toHaveAccessibleDescription(/Ce qui part avec chaque message : ta demande, le fil de la conversation, ton profil et tes consignes/);
  });

  it('vaut pour n’importe quel fournisseur cloud', () => {
    render(<SecurityStep provider="anthropic" onNext={vi.fn()} onBack={vi.fn()} />);

    const texte = texteDuConsentement();
    expect(texte).not.toMatch(/Anthropicpour/);
    expect(texte).toContain("J'accepte que THÉRÈSE envoie mes demandes à Anthropic Ce qui part avec chaque message");
    expect(screen.getByRole('checkbox')).toHaveAccessibleName("J'accepte que THÉRÈSE envoie mes demandes à Anthropic");
    expect(screen.getByRole('checkbox')).toHaveAccessibleDescription(/^Ce qui part avec chaque message : ta demande,/);
  });
});
