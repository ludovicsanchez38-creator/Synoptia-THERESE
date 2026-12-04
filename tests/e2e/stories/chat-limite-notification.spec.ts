import { expect, test } from '@playwright/test';

import { authentifierAmorcageNavigateur, BACKEND_URL } from './helpers/backend';
import { passerLaMiseEnRoute } from './helpers/surfaces';

test.use({ reducedMotion: 'reduce' });

test('un avertissement d’utilisation laisse le prochain envoi accessible', async ({ page, request, baseURL }, info) => {
  const origine = new URL(baseURL!).origin;
  const headers = { 'access-control-allow-origin': origine };
  await page.route('**/*', (route) => {
    const destination = new URL(route.request().url()).origin;
    return destination === origine || destination === BACKEND_URL ? route.fallback() : route.abort();
  });
  await passerLaMiseEnRoute(request);
  await authentifierAmorcageNavigateur(page);
  await page.route(`${BACKEND_URL}/api/config/llm`, (route) => route.fulfill({ headers, json: {
    provider: 'ollama', model: 'fictif', available: true, available_models: [],
  } }));

  const avertissement = 'THÉRÈSE estime que ce message portera ton utilisation à 83 % de sa limite quotidienne.';
  const demandes: { message: string; fil: string }[] = [];
  await page.route(`${BACKEND_URL}/api/chat/send`, async (route) => {
    if (route.request().method() === 'OPTIONS') return route.continue();
    const demande = route.request().postDataJSON();
    demandes.push({ message: demande.message, fil: demande.conversation_id });
    const chunks = demandes.length === 1 ? [{ type: 'warning', content: avertissement }] : [];
    chunks.push({ type: 'text', content: `Réponse fictive ${demandes.length}.` }, { type: 'done', content: '' });
    await route.fulfill({
      headers,
      contentType: 'text/event-stream',
      body: chunks.map((chunk) => `data: ${JSON.stringify({ ...chunk, conversation_id: demande.conversation_id })}\n\n`).join(''),
    });
  });

  await page.goto('/');
  const nouvelleConversation = page.getByRole('navigation', { name: 'Navigation principale' })
    .getByRole('button', { name: 'Nouvelle conversation' });
  await nouvelleConversation.click();
  const message = page.getByRole('textbox', { name: 'Message à THÉRÈSE' });
  const envoyer = page.getByRole('button', { name: 'Envoyer le message' });
  await message.fill('Décris le devis fictif.');
  await envoyer.click();
  const notifications = page.getByRole('region', { name: 'Notifications' });
  const avis = notifications.getByText(avertissement);
  const fermer = notifications.getByRole('button', { name: 'Fermer la notification : Limite d’utilisation' });
  await expect(avis).toBeVisible();
  await expect(fermer).toBeVisible();

  await expect(envoyer).toBeVisible();
  await nouvelleConversation.click();
  await message.fill('Relis le montant fictif.');
  await expect(envoyer).toBeEnabled();
  await expect(avis).toBeVisible();
  await page.screenshot({ path: info.outputPath('avertissement-et-envoi.png'), animations: 'disabled' });
  const envoiSousLePointeur = await envoyer.evaluate((bouton) => {
    const { x, y, width, height } = bouton.getBoundingClientRect();
    return bouton.contains(document.elementFromPoint(x + width / 2, y + height / 2));
  });
  expect(envoiSousLePointeur).toBe(true);
  await envoyer.click();
  await expect.poll(() => demandes.map(({ message }) => message))
    .toEqual(['Décris le devis fictif.', 'Relis le montant fictif.']);
  expect(demandes[1].fil).not.toBe(demandes[0].fil);

  await fermer.click();
  await expect(avis).toHaveCount(0);
});
