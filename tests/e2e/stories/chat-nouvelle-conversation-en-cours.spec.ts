import { expect, test } from '@playwright/test';

import { authentifierAmorcageNavigateur, BACKEND_URL } from './helpers/backend';
import { boutonDesConversations, passerLaMiseEnRoute } from './helpers/surfaces';

const CORRECTION = 'Dans le classeur, l’électricité n’est pas à Camille : personne n’est encore désigné pour la demander à la mairie. Corrige ce point et refais le classeur.';
const REPRISE = 'Reprenons l’outil de suivi de ma réunion : dis-moi où nous en sommes et quelle est la prochaine action. Ne modifie rien.';

for (const entree of ['barre', 'raccourci', 'tiroir'] as const) {
  test(`ouvre un nouveau fil depuis ${entree} sans envoyer de message dans l’ancien`, async ({ page, request, baseURL }, info) => {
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

    const demandes: { message: string; fil: string }[] = [];
    let finirLaCorrection!: () => void;
    const correctionEnCours = new Promise<void>((resoudre) => { finirLaCorrection = resoudre; });
    await page.route(`${BACKEND_URL}/api/chat/send`, async (route) => {
      if (route.request().method() === 'OPTIONS') return route.continue();
      const demande = route.request().postDataJSON();
      demandes.push({ message: demande.message, fil: demande.conversation_id });
      if (demande.message === CORRECTION) await correctionEnCours;
      const chunks = [
        { type: 'text', content: demande.message === CORRECTION ? 'Correction faite.' : 'Reprise dans le nouveau fil.' },
        { type: 'done' },
      ];
      await route.fulfill({ headers, contentType: 'text/event-stream', body: chunks
        .map((chunk) => `data: ${JSON.stringify({ ...chunk, conversation_id: demande.conversation_id })}\n\n`).join('') });
    });

    await page.goto('/');
    const nouvelle = page.locator('[data-entree="chat.new"]');
    await nouvelle.click();
    const message = page.getByRole('textbox', { name: 'Message à THÉRÈSE' });
    await message.fill(CORRECTION);
    await message.press('Enter');
    try {
      await expect.poll(() => demandes.map((demande) => demande.message)).toEqual([CORRECTION]);
      if (entree === 'raccourci') await page.keyboard.press('Control+n');
      else if (entree === 'tiroir') {
        await boutonDesConversations(page).click();
        await page.getByRole('region', { name: 'Conversations', exact: true })
          .getByRole('button', { name: 'Nouvelle conversation', exact: true }).click();
      } else await nouvelle.click();

      const dialogue = page.getByRole('dialog', { name: 'Nouvelle conversation' });
      await expect(dialogue).toBeVisible();
      await expect(dialogue.getByText('Une réponse est en cours dans ce fil.')).toBeVisible();
      const ouvrir = dialogue.getByRole('button', { name: 'Ouvrir la nouvelle conversation' });
      await expect(ouvrir).toBeDisabled();
      const rester = dialogue.getByRole('button', { name: 'Rester dans ce fil' });
      await expect(rester).toBeFocused();
      await page.keyboard.press('Tab');
      await expect(rester).toBeFocused();
      await page.keyboard.insertText(REPRISE);
      await expect(page.getByRole('textbox', { name: 'Message à THÉRÈSE', includeHidden: true })).not.toHaveValue(REPRISE);
      await page.screenshot({ path: info.outputPath('reponse-en-cours.png'), animations: 'disabled' });
      finirLaCorrection();
      await expect(ouvrir).toBeEnabled();
      await page.keyboard.press('Tab');
      await expect(ouvrir).toBeFocused();
      await page.keyboard.press('Enter');
      await expect(dialogue).toBeHidden();
      await expect(message).toBeFocused();
      await page.keyboard.insertText(REPRISE);
      await page.keyboard.press('Enter');
      await expect(page.getByText('Reprise dans le nouveau fil.')).toBeVisible();
      expect(demandes.map((demande) => demande.message)).toEqual([CORRECTION, REPRISE]);
      expect(demandes[0].fil).toBeTruthy();
      expect(demandes[1].fil).toBeTruthy();
      expect(demandes[1].fil).not.toBe(demandes[0].fil);
      await page.screenshot({ path: info.outputPath('nouveau-fil.png'), animations: 'disabled' });
    } finally {
      finirLaCorrection();
    }
  });
}
