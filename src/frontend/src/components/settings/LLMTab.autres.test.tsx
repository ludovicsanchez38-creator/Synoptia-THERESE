/**
 * P-085 (lot 0.74) : la grille des quatorze services noyait les six
 * fournisseurs secondaires (DeepSeek, GLM, Kimi, Qwen, MiniMax, Infomaniak)
 * parmi les principaux. Une carte « Autres » les regroupe, dépliée seulement
 * si l'un d'eux est courant ou muni d'une clé.
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { CLOUD_CONSENT_KEY } from '../../lib/consent';
import { installLocalStorageStub } from '../../test/localStorage-stub';
import { describe, expect, it, vi } from 'vitest';

import { LLMTab, PROVIDERS } from './LLMTab';

vi.mock('../../lib/catalogueModeles', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  chargerCatalogue: vi.fn(async () => null),
}));

type Props = Partial<React.ComponentProps<typeof LLMTab>>;
function rendre(props: Props = {}) {
  return render(
    <LLMTab
      selectedProvider="anthropic" selectedModel="claude-sonnet-4-6" apiKeys={{}} corruptedKeys={[]}
      apiKeyInput="" setApiKeyInput={vi.fn()} showApiKey={false} setShowApiKey={vi.fn()} ollamaStatus={null}
      ollamaModels={[]} systemResources={null} saving={false} saved={false} error={null} setError={vi.fn()}
      onSelectProvider={vi.fn()} onSelectModel={vi.fn()} onSaveApiKey={vi.fn()} {...props}
    />,
  );
}
const groupe = () => screen.getByRole('group', { name: 'Choix du service d’IA' });
const cartes = () => groupe().querySelectorAll('button[aria-pressed]');

describe('LLMTab - P-085, les fournisseurs secondaires derrière « Autres »', () => {
  it('au repos : huit cartes et une carte « Autres (+7) » repliée et quinze cartes après ouverture', () => {
    rendre();
    expect(cartes()).toHaveLength(8);
    const autres = screen.getByRole('button', { name: /Autres \(\+7\)/ });
    expect(autres).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('button', { name: /^Kimi/ })).toBeNull();
    fireEvent.click(autres);
    expect(cartes()).toHaveLength(15);
    expect(screen.getByRole('button', { name: /^Kimi/ })).toBeInTheDocument();
  });

  it('un secondaire courant reste visible parmi les cartes, et « Réduire » ne peut pas le masquer (audit release)', () => {
    rendre({ selectedProvider: 'qwen', selectedModel: 'qwen-max' });
    expect(screen.getByRole('button', { name: /^Qwen/ })).toHaveAttribute('aria-pressed', 'true');
    expect(cartes()).toHaveLength(9);
    const bascule = screen.getByRole('button', { name: /Autres \(\+6\)/ });
    fireEvent.click(bascule);
    expect(cartes()).toHaveLength(15);
    fireEvent.click(screen.getByRole('button', { name: /Réduire les autres services/ }));
    expect(cartes()).toHaveLength(9);
    expect(screen.getByRole('button', { name: /^Qwen/ })).toBeInTheDocument();
  });

  it.each([
    ['Kimi K3.1 Pro', 'hf:moonshotai/Kimi-K3.1-Pro'],
    ['DeepSeek V4.1 Flash (1017)', 'hf:deepseek-ai/DeepSeek-V4.1-Flash-1017'],
    ['DeepSeek V4.1 Flash (1214)', 'hf:deepseek-ai/DeepSeek-V4.1-Flash-1214'],
    ['Ergo', 'hf:Amazon-FMR/Ergo'],
  ])('sélectionne %s chez Synthetic en conservant son identifiant API', async (nom, id) => {
    const onSelectModel = vi.fn();
    rendre({
      selectedProvider: 'synthetic', selectedModel: 'syn:large:text',
      apiKeys: { synthetic: true }, onSelectModel,
    });
    const selecteur = await screen.findByRole('combobox', { name: 'Modèle' });
    expect(selecteur).toHaveValue('syn:large:text');
    const modele = screen.getByRole('option', { name: nom });
    expect(modele).toHaveValue(id);
    fireEvent.change(selecteur, { target: { value: id } });
    expect(onSelectModel).toHaveBeenCalledExactlyOnceWith(id);
    expect(screen.getByRole('link', { name: 'Politique de confidentialité de Synthetic' }))
      .toHaveAttribute('href', 'https://synthetic.new/policies/privacy');
  });

  it.each(PROVIDERS.filter((fournisseur) => fournisseur.models.length > 0))(
    'décrit l’effort pour $name sans citer de modèle périmé',
    async ({ id, models }) => {
      rendre({ selectedProvider: id, selectedModel: models[0].id });

      const effort = await screen.findByRole('combobox', { name: 'Effort de raisonnement' });
      expect(effort).toHaveAccessibleDescription(
        /^L’effort s’applique aux modèles compatibles\. En mode Auto, le modèle choisit l’effort\./,
      );
    },
  );

  it('la bascule est un seul bouton persistant : le focus ne tombe pas sur body (audit release)', () => {
    rendre();
    const bascule = screen.getByRole('button', { name: /Autres \(\+7\)/ });
    bascule.focus();
    fireEvent.click(bascule);
    expect(document.activeElement).toBe(bascule);
    expect(bascule).toHaveAttribute('aria-expanded', 'true');
    expect(bascule).toHaveAttribute('aria-controls');
    // H1 UX : cible de 36 px (min-h-9), plus un lien de 20 px.
    expect(bascule.className).toMatch(/min-h-9|h-9/);
    fireEvent.click(bascule);
    expect(document.activeElement).toBe(bascule);
    expect(bascule).toHaveAttribute('aria-expanded', 'false');
  });
});

it('P-003 : indique le modèle configuré et garde la procédure accessible dans les réglages', () => {
  rendre({ apiKeys: { anthropic: true } });
  expect(screen.getByText(/Service d’IA configuré/).closest('p')).toHaveTextContent(/Claude.*Sonnet 4\.6/);
  const resume = screen.getByText('Pour recevoir ta première réponse');
  const procedure = resume.closest('details')!;
  expect(procedure).not.toHaveAttribute('open');
  fireEvent.click(resume);
  expect(procedure).toHaveAttribute('open');
  expect(screen.getByRole('link', { name: 'Créer une clé Claude' })).toBeVisible();
});

describe('j-mac-008, accord pour les messages', () => {
  function profil(fournisseur: 'gemini' | 'grok' | 'openrouter', autorise: boolean) {
    installLocalStorageStub();
    const grants = Object.fromEntries([
      ...['anthropic', 'openai', 'synthetic', 'mistral', 'board'].map(provider => ({ purpose: 'llm', provider })),
      { purpose: 'images', provider: fournisseur },
      ...(autorise ? [{ purpose: 'llm', provider: fournisseur }] : []),
    ].map(accord => [accord.purpose + ':' + accord.provider, accord]));
    const etat = JSON.stringify({ version: '2', grants });
    localStorage.setItem(CLOUD_CONSENT_KEY, etat);
    rendre({
      selectedProvider: fournisseur, selectedModel: 'modele',
      apiKeys: { [fournisseur]: true },
    });
    expect(localStorage.getItem(CLOUD_CONSENT_KEY)).toBe(etat);
  }

  it.each(['gemini', 'grok', 'openrouter'] as const)(
    'guide du service configuré vers la confirmation de la conversation pour %s',
    fournisseur => {
      profil(fournisseur, false);
      expect(screen.getByText('Service d’IA configuré')).toBeVisible();
      const aide = screen.getByText(/Autoriser et envoyer/);
      expect(aide).toBeVisible();
      expect(aide).toHaveTextContent(/conversation.*sans pièce jointe.*Autoriser et envoyer/);
    },
  );

  it('ne redemande pas un accord déjà donné pour les messages', () => {
    profil('gemini', true);
    expect(screen.queryByText(/Autoriser et envoyer/)).toBeNull();
  });

  it.each(['gemini', 'grok', 'openrouter'] as const)(
    'distingue la clé de l’accord sur le bouton actif de %s',
    fournisseur => {
      profil(fournisseur, false);
      const bouton = screen.getByRole('button', { name: new RegExp('^' + fournisseur, 'i'), pressed: true });
      expect(bouton).toHaveAccessibleName(/Clé enregistrée.*Accord demandé au premier message/);
      expect(screen.getAllByText('Accord demandé au premier message.')).toHaveLength(1);
    },
  );

  it('ne promet pas de confirmation pour le service déjà autorisé', () => {
    profil('gemini', true);
    expect(screen.queryByText('Accord demandé au premier message.')).toBeNull();
  });
});
