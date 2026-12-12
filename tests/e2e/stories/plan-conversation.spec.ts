import { expect, test } from '@playwright/test';

import { BACKEND_URL } from './helpers/backend';
import { ouvrirLApplication } from './helpers/surfaces';

test('le plan laisse lire la demande choisie à 800 × 600 (j-tour-146)', async ({ page, request }) => {
  await page.setViewportSize({ width: 800, height: 600 });
  const conversation = {
    id: 'commandes', title: 'Suivi des commandes', message_count: 24,
    created_at: '2026-12-10T12:00:00Z', updated_at: '2026-12-10T13:00:00Z',
  };
  const messages = Array.from({ length: 12 }, (_, i) => [
    { id: 'question-' + i, role: 'user', content: `Où en est la commande ${i + 1} ?` },
    { id: 'reponse-' + i, role: 'assistant', content: `Commande ${i + 1} en préparation.` },
  ]).flat().map(m => ({ ...m, conversation_id: conversation.id, created_at: conversation.created_at }));
  const lectures = new Map<string, unknown>([
    ['/api/chat/conversations', [conversation]],
    ['/api/chat/conversations/commandes', conversation],
    ['/api/chat/conversations/commandes/messages', messages],
    ['/api/config/llm', { provider: 'ollama', model: 'fictif', available_models: [], available: false }],
  ]);
  await page.route(BACKEND_URL + '/api/**', route => {
    const chemin = new URL(route.request().url()).pathname;
    if (route.request().method() !== 'GET' || !lectures.has(chemin)) return route.fallback();
    return route.fulfill({ json: lectures.get(chemin), headers: { 'access-control-allow-origin': '*' } });
  });
  await ouvrirLApplication(page, request);
  await page.getByTestId('barre-fil').filter({ hasText: conversation.title }).press('Enter');
  const fil = page.getByTestId('chat-message-item');
  await expect(fil.getByText('Commande 12 en préparation.', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Plan de la conversation' }).press('Enter');
  const plan = page.getByRole('navigation', { name: 'Plan de la conversation' });
  const choix = plan.getByRole('button', { name: /Demande 6 ·/ });
  await choix.press('Enter');
  await expect(choix).toBeInViewport({ ratio: 1 });
  await expect(fil.getByText('Où en est la commande 6 ?', { exact: true })).toBeInViewport({ ratio: 1 });
});
