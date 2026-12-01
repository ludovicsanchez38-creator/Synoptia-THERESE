import { expect, test } from '@playwright/test';

import { BACKEND_URL } from './helpers/backend';
import { ouvrirLaSurface } from './helpers/surfaces';

test('la trame, l’éditeur et les pistes restent accessibles à 375 px (j-metier-013)', async ({ page, baseURL }, info) => {
  if (!baseURL) throw new Error('URL du frontend de recette manquante');
  const origineFrontend = new URL(baseURL).origin;
  const profil = info.outputPath('profil-fictif');
  const date = '2026-12-01T08:00:00Z';
  const section = {
    id: 'pression', document_id: 'suivi-pompes', title: 'Mesurer la pression', brief: '', content: '', summary: '',
    order: 0, depth: 0, status: 'vide', orphan: false, created_at: date, updated_at: date,
  };
  const document = {
    id: section.document_id, title: 'Plan · Suivi des essais de pompes', status: 'en_cours', brief: '',
    project_id: null, contact_id: null, created_at: date, updated_at: date, sections_total: 1, sections_validees: 0,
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
    '/api/documents': [document],
    [`/api/documents/${document.id}`]: { ...document, sections: [section], pistes: [] },
  };

  await page.setViewportSize({ width: 375, height: 800 });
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
  const atelier = page.getByTestId('document-workspace');
  const trame = atelier.getByTestId('outline-tree');
  await trame.locator('button').filter({ hasText: section.title }).press('Enter');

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
