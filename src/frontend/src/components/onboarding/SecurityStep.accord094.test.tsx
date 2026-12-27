import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { SecurityStep } from './SecurityStep';
import { TEXTES_ONBOARDING } from './textes';

const accord = [
  "J'accepte que THÉRÈSE envoie mes demandes à Mistral",
  "Ce qui part avec chaque message : ta demande, le fil de la conversation, ton profil et tes consignes s'ils sont remplis, et ce que THÉRÈSE lit pour te répondre (mails, fiches contacts, factures, agenda, tâches). Il y aura donc des informations sur tes clients.",
  "Ce qui demande un autre accord, la première fois : le contenu de tes documents, tes fiches mémoire, ta voix, les images.",
  "Ce qui ne part jamais : les mots de passe et les clés que tu enregistres dans THÉRÈSE. N'en écris pas dans la conversation.",
  "Tes clients te confient leurs informations : n'envoie pas celles que la loi ou un contrat t'interdit de confier à un prestataire, comme un dossier médical.",
  "Tu peux retirer cet accord dans Paramètres, Sécurité et confidentialité.",
];

beforeEach(() => vi.clearAllMocks());

it('reprend les six paragraphes et la fiche validés au mot près', () => {
  render(<SecurityStep provider="mistral" onNext={vi.fn()} onBack={vi.fn()} />);
  const caseAccord = screen.getByRole('checkbox');
  const paragraphes = caseAccord.closest('label')!.querySelectorAll('p');
  expect(Array.from(paragraphes, p => p.textContent)).toEqual(accord);
  expect(caseAccord).toHaveAccessibleName(accord[0]);
  expect(caseAccord).toHaveAccessibleDescription(accord.slice(1).join(' '));
  expect(TEXTES_ONBOARDING.risques.find(r => r.id === 'cloud')?.description).toBe(
    "Tes messages, et ce que THÉRÈSE lit pour y répondre, sont envoyés aux serveurs du service choisi (Mistral, Anthropic, OpenAI...). Rien ne part tant que tu n'as pas donné ton accord, service par service.",
  );
});

it('précise séparément la limite des outils du forfait et garde son accord lié au compte', () => {
  render(<SecurityStep provider="chatgpt" destinationCompte="chatgpt-exemple" onNext={vi.fn()} onBack={vi.fn()} />);
  const caseAccord = screen.getByRole('checkbox');
  expect(caseAccord).toHaveAccessibleName(accord[0].replace('Mistral', 'OpenAI via le forfait ChatGPT'));
  expect(caseAccord).toHaveAccessibleDescription(/texte extrait.*sans accès direct aux outils/i);
  fireEvent.click(caseAccord);
  fireEvent.click(screen.getByTestId('onboarding-next-btn'));
  const ecritures = vi.mocked(localStorage.setItem).mock.calls;
  const enregistre = JSON.parse(String(ecritures.find(([cle]) => cle === 'therese-cloud-consent')![1]));
  expect(Object.keys(enregistre.grants)).toEqual(['llm:chatgpt-exemple']);
  expect(enregistre.grants['llm:chatgpt-exemple'].textVersion).toBe('4');
  const file = ecritures.find(([cle]) => cle.startsWith('therese-cloud-consent-pending') && !cle.endsWith(':revision'));
  expect(JSON.parse(String(file![1])).at(-1)).toMatchObject({ text_version: '4', purpose: 'llm', provider: 'chatgpt-exemple' });
});
