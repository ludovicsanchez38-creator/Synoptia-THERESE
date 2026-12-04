import { writeFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';

import { authentifierAmorcageNavigateur, BACKEND_URL } from './helpers/backend';
import { passerLaMiseEnRoute } from './helpers/surfaces';

for (const largeur of [375, 1280]) {
  test(`le diagnostic et les réglages IA restent lisibles à ${largeur} px (j89-bureau-003)`, async ({ page, request, baseURL }, testInfo) => {
    if (!baseURL) throw new Error('URL du frontend de recette manquante');
    const origineFrontend = new URL(baseURL).origin;
    await page.setViewportSize({ width: largeur, height: 900 });
    await passerLaMiseEnRoute(request);
    await authentifierAmorcageNavigateur(page);
    await page.route('**/*', async (route) => {
      const { origin } = new URL(route.request().url());
      if (origin === origineFrontend || origin === BACKEND_URL) return route.fallback();
      return route.abort();
    });
    await page.route(`${BACKEND_URL}/api/config/llm`, async (route) => {
      if (route.request().method() !== 'GET') return route.fallback();
      return route.fulfill({
        headers: { 'access-control-allow-origin': origineFrontend },
        json: { provider: 'synthetic', model: 'syn:large:text', available_models: [], available: false },
      });
    });

    await page.goto('/');
    await page.getByRole('button', { name: 'Nouvelle conversation', exact: true }).click();
    const saisie = page.getByRole('textbox', { name: 'Message à THÉRÈSE' });
    const bandeau = page.getByTestId('chat-model-unavailable');
    await expect(saisie).toBeEnabled();
    await saisie.fill('Rédige un texte.');
    await expect(bandeau.getByText('Synthetic n’a pas de clé', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Envoyer le message' })).toBeDisabled();
    const diagnostic = bandeau.getByText(/Le service choisi ne peut pas répondre/);
    const reglages = bandeau.getByRole('button', { name: 'Ouvrir les réglages IA' });
    await page.evaluate(() => document.fonts.ready);
    const capture = testInfo.outputPath('bandeau.png');
    await bandeau.screenshot({ path: capture, animations: 'disabled' });
    await testInfo.attach('bandeau', { path: capture, contentType: 'image/png' });
    const [boiteBandeau, boiteDiagnostic, boiteReglages] = await Promise.all([
      bandeau.boundingBox(), diagnostic.boundingBox(), reglages.boundingBox(),
    ]);
    if (!boiteBandeau || !boiteDiagnostic || !boiteReglages) throw new Error('Bandeau incomplet');
    const lignes = await diagnostic.evaluate((texte) => {
      const contenu = document.createRange();
      contenu.selectNodeContents(texte);
      return contenu.getClientRects().length;
    });
    const mesures = testInfo.outputPath('mesures.json');
    await writeFile(mesures, JSON.stringify({ boiteBandeau, boiteDiagnostic, boiteReglages, lignes }));
    await testInfo.attach('mesures', { path: mesures, contentType: 'application/json' });
    if (largeur === 375) {
      expect.soft(boiteReglages.y, 'le bouton laisse toute la ligne au diagnostic')
        .toBeGreaterThanOrEqual(boiteDiagnostic.y + boiteDiagnostic.height);
      expect.soft(lignes, 'le diagnostic tient en quatre lignes au plus').toBeLessThanOrEqual(4);
    } else {
      expect(boiteReglages.x).toBeGreaterThanOrEqual(boiteDiagnostic.x + boiteDiagnostic.width);
    }
    await expect(reglages).toBeInViewport({ ratio: 1 });
    await reglages.press('Enter');
    const dialogue = page.getByRole('dialog', { name: 'Paramètres' });
    await expect(dialogue).toHaveAttribute('data-active-tab', 'ai');
    await page.keyboard.press('Escape');
    await expect(dialogue).toBeHidden();
    await expect(reglages).toBeFocused();
  });
}
