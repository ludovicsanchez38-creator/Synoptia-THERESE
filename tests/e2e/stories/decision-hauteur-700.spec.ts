import { expect, test } from '@playwright/test';

import { BACKEND_URL } from './helpers/backend';

/**
 * Carte des personas du 05/12 (Patrick, plombier, 1 366 × 700, une seule
 * clé) : « Qui reçoit la question » était sous la ligne de flottaison ; il
 * fallait défiler pour voir à qui partait la question avant de préparer.
 * À 700 px de haut, le titre et le premier conseiller sont visibles d'emblée.
 * Moteur entièrement simulé : aucune clé réelle, aucune délibération.
 */
const UNE_CLE = {
  disponibles: [{ fournisseur: 'mistral', modele: 'mistral-large-4-0' }],
  par_defaut: { analyst: 'mistral', strategist: 'mistral', devil: 'mistral', pragmatic: 'mistral', visionary: 'mistral' },
  historiques: { analyst: 'anthropic', strategist: 'openai', devil: 'grok', pragmatic: 'mistral', visionary: 'gemini' },
  synthese: null,
};

test('à 1 366 × 700, le choix des fournisseurs du Board est visible sans défiler', async ({ page }, infos) => {
  await page.setViewportSize({ width: 1366, height: 700 });
  const reponses: Record<string, unknown> = {
    '/health': { status: 'ok', version: 'recette' },
    '/api/auth/token': { token: 'jeton-fictif-de-recette' },
    '/api/config/stats': { data_dir: '/profil-fictif' },
    '/api/config/onboarding-complete': { completed: true },
    '/api/config/profile': { name: 'Patrick Essai', display_name: 'Patrick' },
    '/api/config/preferences': { preferences: {} },
    '/api/processing-tasks': { traitements: [] },
    '/api/board/fournisseurs': UNE_CLE,
  };
  await page.route(`${BACKEND_URL}/**`, async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname.startsWith('/api/board/deliberate')) return route.abort();
    await route.fulfill({ json: reponses[pathname] ?? [], headers: { 'access-control-allow-origin': '*' } });
  });
  await page.goto('/');
  await page.getByRole('group', { name: 'Vues' }).getByRole('button', { name: 'Décision', exact: true }).click();

  const titre = page.getByRole('heading', { name: 'Qui reçoit la question' });
  await expect(titre).toBeVisible({ timeout: 15000 });
  const premier = page.getByLabel('L\'Analyste', { exact: true });
  await expect(premier).toHaveValue('mistral');
  await infos.attach('decision-700', { body: await page.screenshot({ animations: 'disabled' }), contentType: 'image/png' });
  await expect(titre).toBeInViewport({ ratio: 1 });
  await expect(premier).toBeInViewport({ ratio: 1 });
  // La question reste en tête, et lisible.
  await expect(page.getByRole('textbox', { name: 'Question stratégique' })).toBeInViewport({ ratio: 1 });
});
