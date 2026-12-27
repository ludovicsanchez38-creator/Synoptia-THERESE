/**
 * Libellés lisibles des fournisseurs d'IA, partagés par l'assistant de mise
 * en route (consentement) et le composeur (bandeau cloud).
 *
 * #294 / D202 (cycle 6) : deux tables partielles vivaient dans SecurityStep
 * et ChatInput ; les quatre fournisseurs compatibles OpenAI ajoutés en
 * 0.43.4 y manquaient et la phrase de consentement affichait « vers glm ».
 * Le type `Record<LLMProvider, string>` oblige à compléter la table à chaque
 * ajout de fournisseur.
 */
import { nomCourtImage } from './fournisseurImage';
import type { LLMProvider } from '../services/api/config';

export const LIBELLES_FOURNISSEURS: Record<LLMProvider, string> = {
  anthropic: 'Anthropic',
  openai: 'OpenAI',
  chatgpt: 'OpenAI via le forfait ChatGPT',
  gemini: 'Google Gemini',
  mistral: 'Mistral',
  grok: 'xAI',
  openrouter: 'OpenRouter',
  perplexity: 'Perplexity',
  deepseek: 'DeepSeek',
  infomaniak: 'Infomaniak',
  ollama: 'Ollama local',
  glm: 'Zhipu GLM',
  kimi: 'Moonshot Kimi',
  qwen: 'Alibaba Qwen',
  minimax: 'MiniMax',
  synthetic: 'Synthetic',
};

/** B-1216 : libellés des moteurs d'images, comme à l'écran de génération. */
const MOTEURS_D_IMAGES: Record<string, string> = {
  'gpt-image-2': nomCourtImage('gpt-image-2'),
  'fal-flux-pro': nomCourtImage('fal-flux-pro'),
  // B-1226 : le nom de l'écran Images, où cet accord est donné.
  'nanobanan-pro': nomCourtImage('nanobanan-pro'),
};

/** Le libellé d'un fournisseur ; l'identifiant lui-même s'il est inconnu. */
export function libelleDuFournisseur(fournisseur: string): string {
  // B-1158 : clé d'accord des modèles Ollama Cloud (lib/ollamaCloud.ts).
  if (fournisseur.startsWith('chatgpt-')) return LIBELLES_FOURNISSEURS.chatgpt;
  if (fournisseur === 'ollama-cloud') return 'Ollama Cloud (ollama.com)';
  // B-1216 : les moteurs d'images ont aussi leurs accords (Confidentialité).
  const moteurDImages = MOTEURS_D_IMAGES[fournisseur];
  if (moteurDImages) return moteurDImages;
  return (LIBELLES_FOURNISSEURS as Record<string, string>)[fournisseur] ?? fournisseur;
}
