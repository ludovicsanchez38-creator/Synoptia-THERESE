import { expect, test, type Page } from '@playwright/test';

import { BACKEND_URL } from './helpers/backend';
import { ouvrirLaSurface } from './helpers/surfaces';

async function ouvrirPlan(page: Page, baseURL: string | undefined, profil: string, titres: string[]) {
  if (!baseURL) throw new Error('URL du frontend de recette manquante');
  const origineFrontend = new URL(baseURL).origin;
  const date = '2026-12-01T08:00:00Z';
  const document = {
    id: 'suivi-pompes', title: 'Plan · Suivi des essais de pompes', status: 'en_cours', brief: '',
    project_id: null, contact_id: null, created_at: date, updated_at: date,
    sections_total: titres.length, sections_validees: 0,
  };
  const sections = titres.map((title, order) => ({
    id: `pression-${order + 1}`, document_id: document.id, title, brief: '', content: '', summary: '',
    order, depth: 0, status: 'vide', orphan: false, created_at: date, updated_at: date,
  }));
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
    '/api/documents': [document],
    [`/api/documents/${document.id}`]: { ...document, sections, pistes: [] },
  };

  await page.addInitScript((dossier) => localStorage.setItem('therese:data-profile', dossier), profil);
  await page.route('**/*', (route) => {
    const { origin, pathname } = new URL(route.request().url());
    if (origin === origineFrontend) return route.continue();
    if (origin !== BACKEND_URL) return route.abort();
    const headers = { 'access-control-allow-origin': '*' };
    if (route.request().method() === 'OPTIONS') {
      return route.fulfill({ status: 204, headers: { ...headers, 'access-control-allow-headers': '*' } });
    }
    if (route.request().method() !== 'GET') return route.fulfill({ status: 405, headers });
    return route.fulfill({ headers, json: lectures[pathname] ?? (pathname.startsWith('/api/config/') ? {} : []) });
  });

  await page.goto('/');
  await ouvrirLaSurface(page, 'documents.open');
  await page.getByTestId('document-card').filter({ hasText: document.title }).press('Enter');
  return page.getByTestId('document-workspace');
}

test('la trame, l’éditeur et les pistes restent accessibles à 375 px (j-metier-013)', async ({ page, baseURL }, info) => {
  await page.setViewportSize({ width: 375, height: 800 });
  const titre = 'Mesurer la pression';
  const atelier = await ouvrirPlan(page, baseURL, info.outputPath('profil-fictif'), [titre]);
  const trame = atelier.getByTestId('outline-tree');
  await trame.locator('button').filter({ hasText: titre }).press('Enter');

  for (const commande of [
    atelier.getByRole('textbox', { name: 'Titre de la section', exact: true }),
    atelier.getByRole('textbox', { name: 'Consigne de la section' }),
    atelier.getByRole('button', { name: 'Retoucher' }),
    atelier.getByRole('button', { name: 'Déplier le volet Pistes' }),
  ]) {
    await commande.scrollIntoViewIfNeeded();
    await expect(commande).toBeInViewport({ ratio: 1 });
  }

  await atelier.getByRole('button', { name: 'Déplier le volet Pistes' }).press('Enter');
  const replier = atelier.getByRole('button', { name: 'Replier le volet Pistes' });
  await replier.scrollIntoViewIfNeeded();
  await expect(replier).toBeInViewport({ ratio: 1 });
  await expect(replier).toBeFocused();
});

for (const largeur of [375, 720]) {
  test(`les titres des sections restent lisibles au clavier à ${largeur} px (j-defauts-049)`, async ({ page, baseURL }, info) => {
    const titres = [
      ...[1, 2, 3, 4, 5].map((visite) => `Projet Pompes Cyprès. Prochaine action pour la visite ${visite}.`),
      'Projet Pompes Cyprès. Réf. POMPECYPRES20261202POSTEHAUTEPRESSIONVANNEREFOULEMENT.',
    ];
    await page.setViewportSize({ width: largeur, height: 600 });
    const atelier = await ouvrirPlan(page, baseURL, info.outputPath('profil-fictif'), titres);
    const trame = atelier.getByTestId('outline-tree');
    const boutonSection = (titre: string) => trame.getByRole('button', { name: `${titre} Vide`, exact: true });
    await expect(boutonSection(titres[0])).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: info.outputPath('trame.png'), animations: 'disabled' });

    for (const titre of titres) {
      const mesure = await boutonSection(titre).getByText(titre, { exact: true }).evaluate((libelle) => {
        const zone = libelle.getBoundingClientRect();
        const texte = document.createRange();
        texte.selectNodeContents(libelle);
        const lignes = Array.from(texte.getClientRects());
        return {
          lignes: lignes.length,
          deborde: lignes.some(({ right, bottom }) => right > zone.right + 1 || bottom > zone.bottom + 1),
        };
      });
      expect.soft(mesure.deborde, titre).toBe(false);
      expect.soft(mesure.lignes, titre).toBeGreaterThan(1);
    }

    await boutonSection(titres[3]).focus();
    await page.keyboard.press('Tab');
    await expect(trame.getByRole('button', { name: `Déplacer ${titres[4]}`, exact: true })).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(boutonSection(titres[4])).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(atelier.getByRole('textbox', { name: 'Titre de la section', exact: true })).toHaveValue(titres[4]);
    const debordement = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(debordement).toBe(0);
    await page.screenshot({ path: info.outputPath('visite-5.png'), animations: 'disabled' });
  });
}
