import { expect, test } from '@playwright/test';

import { BACKEND_URL } from './helpers/backend';
import { ouvrirLaSurface } from './helpers/surfaces';

test('le clavier reste sur Suivantes entre deux pages du journal', async ({ page, baseURL }, info) => {
  if (!baseURL) throw new Error('URL du frontend de recette manquante');
  const origineFrontend = new URL(baseURL).origin;
  const profil = info.outputPath('profil-fictif');
  const date = '2026-12-01T08:00:00Z';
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
    '/api/memory/cards': { items: [], total: 0 },
  };

  await page.setViewportSize({ width: 375, height: 800 });
  await page.addInitScript((dossier) => localStorage.setItem('therese:data-profile', dossier), profil);
  const traces = Array.from({ length: 101 }, (_, i) => ({
    id: `trace-${i + 1}`, type: 'agent_action', title: `Trace ${i + 1}`,
    description: null, contact_id: null, extra_data: '{}', created_at: date,
  }));
  const pagesSuivantesDemandees: number[] = [];
  let livrerDeuxiemePage!: () => void;
  const attente = new Promise<void>(resoudre => { livrerDeuxiemePage = resoudre; });
  await page.route('**/*', async (route) => {
    const { origin, pathname } = new URL(route.request().url());
    if (origin === origineFrontend) return route.continue();
    if (origin !== BACKEND_URL) return route.abort();
    const headers = { 'access-control-allow-origin': '*' };
    if (route.request().method() === 'OPTIONS') {
      return route.fulfill({ status: 204, headers: { ...headers, 'access-control-allow-headers': '*' } });
    }
    if (route.request().method() !== 'GET') return route.fulfill({ status: 405, headers });
    if (pathname === '/api/crm/activities') {
      const params = new URL(route.request().url()).searchParams;
      expect(params.get('type')).toBe('agent_action');
      const skip = Number(params.get('skip') ?? 0);
      const limit = Number(params.get('limit') ?? 50);
      if (skip > 0) pagesSuivantesDemandees.push(skip);
      if (skip === 50) await attente;
      return route.fulfill({ headers, json: traces.slice(skip, skip + limit) });
    }
    return route.fulfill({ headers, json: lectures[pathname] ?? (pathname.startsWith('/api/config/') ? {} : []) });
  });

  await page.goto('/');
  await ouvrirLaSurface(page, 'agent_memory.open');
  await page.getByRole('button', { name: 'Journal des actions confirmées et envois' }).click();
  await expect(page.getByRole('heading', { name: 'Trace 50', exact: true })).toBeVisible();
  const journal = page.getByRole('region', { name: 'Ton journal' });
  const suivantes = journal.getByRole('button', { name: 'Suivantes' });
  await suivantes.focus();
  try {
    await page.keyboard.press('Enter');
    await expect.poll(() => pagesSuivantesDemandees.includes(50)).toBe(true);
    await expect(journal.getByRole('status').filter({ hasText: 'Lecture de tes traces' })).toBeVisible();
    await journal.screenshot({ path: info.outputPath('journal-en-lecture.png'), animations: 'disabled' });
    await expect(suivantes).toBeFocused();
    await expect(suivantes).toHaveAttribute('aria-disabled', 'true');
    await page.keyboard.press('Enter');
  } finally {
    livrerDeuxiemePage();
  }
  await expect(page.getByRole('heading', { name: 'Trace 100', exact: true })).toBeVisible();
  await expect(suivantes).toBeEnabled();
  await expect(suivantes).toBeFocused();
  expect(pagesSuivantesDemandees).toEqual([50]);
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Trace 101', exact: true })).toBeVisible();
  await expect(suivantes).toBeDisabled();
  expect(pagesSuivantesDemandees).toEqual([50, 100]);
});
