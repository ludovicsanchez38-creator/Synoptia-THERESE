import { expect, test } from '@playwright/test';

import { BACKEND_URL } from './helpers/backend';

const date = '2026-12-01T08:00:00Z';
const cas = [
  { largeur: 540, titre: 'Suivi des essais de pompes' },
  { largeur: 375, titre: 'Suivi des essais de pompes · POMPECENTRIFUGE20261201CALIBRATION' },
];

for (const { largeur, titre } of cas) {
  test(`le titre du chat reste entier à ${largeur} px (j-metier-008)`, async ({ page, baseURL }, testInfo) => {
    if (!baseURL) throw new Error('URL du frontend de recette manquante');
    const origineFrontend = new URL(baseURL).origin;
    await page.setViewportSize({ width: largeur, height: 800 });
    const profil = testInfo.outputPath('profil-fictif');
    await page.addInitScript((dossier) => localStorage.setItem('therese:data-profile', dossier), profil);

    const conversation = {
      id: 'suivi-pompes', title: titre, summary: null, message_count: 2,
      created_at: date, updated_at: date, project_id: null, memory_scope: 'global',
    };
    const lectures: Record<string, unknown> = {
      '/health': { status: 'ok', version: 'recette' },
      '/api/auth/token': { token: 'jeton-fictif' },
      '/api/config/stats': { data_dir: profil },
      '/api/config/onboarding-complete': { completed: true },
      '/api/config/profile': { name: 'Louis Terrain', display_name: 'Louis' },
      '/api/config/llm': { provider: 'ollama', model: 'fictif', available_models: [] },
      '/api/config/preferences': { preferences: {} },
      '/api/dashboard/setup-status': { has_email: true, has_calendar: true, has_contacts: true, billing_complete: true, has_invoices: true, has_llm_key: true, indisponibles: [] },
      '/api/dashboard/semaine': { date, mois: date.slice(0, 7), a_venir: [], encaisse_du_mois: {}, prospects_par_etape: {}, indisponibles: [] },
      '/api/dashboard/today': { date, events: [], urgent_tasks: [], due_follow_ups: [], overdue_invoices: [], summary: { events_count: 0, tasks_count: 0, follow_ups_count: 0, overdue_invoices_count: 0 } },
      '/api/processing-tasks': { traitements: [] },
      '/api/consents': { grants: [] },
      '/api/chat/conversations': [conversation],
      [`/api/chat/conversations/${conversation.id}`]: conversation,
      [`/api/chat/conversations/${conversation.id}/messages`]: [
        { id: 'question', role: 'user', content: 'Comparer les courbes', created_at: date },
        { id: 'reponse', role: 'assistant', content: 'Les mesures sont prêtes.', created_at: date },
      ],
    };
    await page.route('**/*', async (route) => {
      const { origin, pathname } = new URL(route.request().url());
      if (origin === origineFrontend) return route.continue();
      if (origin !== BACKEND_URL) return route.abort();
      const headers = { 'access-control-allow-origin': '*' };
      if (route.request().method() === 'OPTIONS') {
        return route.fulfill({ status: 204, headers: {
          ...headers, 'access-control-allow-headers': '*', 'access-control-allow-methods': 'GET',
        } });
      }
      if (route.request().method() !== 'GET') return route.fulfill({ status: 405, headers });
      return route.fulfill({ headers, json: lectures[pathname] ?? (pathname.startsWith('/api/config/') ? {} : []) });
    });

    await page.goto('/');
    await page.getByRole('button', { name: 'Conversations', exact: true }).click();
    const tiroir = page.getByTestId('prototype-conversation-drawer');
    await tiroir.getByRole('button', { name: /^Suivi des essais de pompes/ }).click();
    await expect(tiroir).toBeHidden();

    const chat = page.getByTestId('prototype-chat-surface');
    const entete = chat.locator('header').first();
    const titreAffiche = entete.getByRole('heading', { name: titre, exact: true });
    const projet = entete.getByRole('combobox', { name: /Projet de cette conversation/ });
    const fermer = entete.getByRole('button', { name: 'Fermer la conversation' });
    await expect(chat.getByText('Comparer les courbes', { exact: true })).toBeVisible();
    await expect(titreAffiche).toBeAttached();
    await page.evaluate(() => document.fonts.ready);
    await testInfo.attach('fenêtre étroite', { body: await page.screenshot(), contentType: 'image/png' });

    // Une boîte visible peut quand même couper le texte par une ellipse ou au-dessus du chat.
    const mesures = await titreAffiche.evaluate((element) => {
      const texte = document.createRange();
      texte.selectNodeContents(element);
      const lignes = texte.getBoundingClientRect();
      const boiteTitre = element.getBoundingClientRect();
      const boiteEntete = element.closest('header')!.getBoundingClientRect();
      const sousTitre = element.nextElementSibling!.getBoundingClientRect();
      return {
        largeurTitre: boiteTitre.width,
        debordementHorizontal: Math.max(0, lignes.right - boiteTitre.right),
        debordementHaut: Math.max(0, boiteEntete.top - lignes.top),
        debordementBas: Math.max(0, sousTitre.bottom - boiteEntete.bottom),
      };
    });
    await testInfo.attach('mesures', { body: JSON.stringify(mesures), contentType: 'application/json' });
    expect.soft(mesures.largeurTitre, 'le titre dispose d’une largeur positive').toBeGreaterThan(0);
    expect.soft(mesures.debordementHorizontal, 'le texte dépasse de sa boîte à droite').toBeLessThan(1);
    expect.soft(mesures.debordementHaut, 'le titre dépasse au-dessus de l’en-tête').toBeLessThan(1);
    expect.soft(mesures.debordementBas, 'le sous-titre dépasse sous l’en-tête').toBeLessThan(1);

    await expect(projet).toBeInViewport({ ratio: 1 });
    await expect(fermer).toBeInViewport({ ratio: 1 });
    await fermer.click();
    await expect(chat).toBeHidden();
  });
}
