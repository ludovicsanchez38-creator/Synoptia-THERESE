import { expect, test, type Locator, type Page } from '@playwright/test';

import { BACKEND_URL } from './helpers/backend';
import { boutonDesConversations } from './helpers/surfaces';

const date = '2026-12-02T08:00:00Z';
const reponse = [
  '## Mesures',
  'Consulte le [carnet](https://exemple.invalid/carnet).',
  '| Pompe | Débit |\n| --- | --- |\n| Alpha | 12 litres |',
  '```python\nprint("BLOC_NON_LU")\n```',
].join('\n\n');
const dictee = 'Donne-moi le débit de la pompe Alpha.';

test.use({
  launchOptions: { args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] },
});
test.describe.configure({ timeout: 50000 });

function wavDeRecette(): Buffer {
  const taux = 16000;
  const pcm = Buffer.alloc(taux * 2 * 15);
  for (let i = 0; i < pcm.length / 2; i++) {
    pcm.writeInt16LE(Math.round(600 * Math.sin(i * 2 * Math.PI * 330 / taux)), i * 2);
  }
  const entete = Buffer.alloc(44);
  entete.write('RIFF', 0);
  entete.writeUInt32LE(36 + pcm.length, 4);
  entete.write('WAVEfmt ', 8);
  entete.writeUInt32LE(16, 16);
  entete.writeUInt16LE(1, 20);
  entete.writeUInt16LE(1, 22);
  entete.writeUInt32LE(taux, 24);
  entete.writeUInt32LE(taux * 2, 28);
  entete.writeUInt16LE(2, 32);
  entete.writeUInt16LE(16, 34);
  entete.write('data', 36);
  entete.writeUInt32LE(pcm.length, 40);
  return Buffer.concat([entete, pcm]);
}

async function frapperJusqua(page: Page, nom: string | RegExp, racine: Page | Locator = page) {
  const bouton = racine.getByRole('button', { name: nom, exact: true });
  for (let i = 0; i < 80; i++) {
    await page.keyboard.press('Tab');
    if (await bouton.and(page.locator(':focus')).count()) return;
  }
  await expect(bouton).toBeFocused();
}

async function ouvrirChat(page: Page, baseURL: string, profil: string, voixInstallee = true) {
  const origineFrontend = new URL(baseURL).origin;
  const conversation = {
    id: 'suivi-pompes', title: 'Suivi des pompes', summary: null, message_count: 2,
    created_at: date, updated_at: date, project_id: null, memory_scope: 'global',
  };
  const lectures: Record<string, unknown> = {
    '/health': { status: 'ok', version: 'recette' },
    '/api/auth/token': { token: 'jeton-fictif' },
    '/api/config/stats': { data_dir: profil },
    '/api/config/onboarding-complete': { completed: true },
    '/api/config/profile': { name: 'Lou Terrain', display_name: 'Lou' },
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
      { id: 'historique', role: 'assistant', content: 'Les mesures sont prêtes.', created_at: date },
    ],
    '/api/voice/local/status': {
      ready: voixInstallee, tts_available: true, tts_voice_downloaded: voixInstallee,
      setup: { state: 'idle' },
    },
  };
  const appels = { dictées: 0, nuage: 0, envoyes: [] as string[], lus: [] as string[] };
  await page.addInitScript((dossier) => {
    localStorage.setItem('therese:data-profile', dossier);
    localStorage.setItem('therese-voice-local', 'false');
    let lectures = 0;
    let lecturesFermees = 0;
    const demarrer = AudioBufferSourceNode.prototype.start;
    AudioBufferSourceNode.prototype.start = function (...args) {
      demarrer.apply(this, args);
      document.documentElement.dataset.lectures = String(++lectures);
    };
    const fermer = AudioContext.prototype.close;
    AudioContext.prototype.close = async function () {
      await fermer.call(this);
      document.documentElement.dataset.lecturesFermees = String(++lecturesFermees);
    };
  }, profil);
  await page.route('**/*', async (route) => {
    const { origin, pathname } = new URL(route.request().url());
    if (origin === origineFrontend) return route.continue();
    if (origin !== BACKEND_URL) return route.abort();
    const headers = { 'access-control-allow-origin': '*' };
    if (route.request().method() === 'OPTIONS') {
      return route.fulfill({ status: 204, headers: {
        ...headers, 'access-control-allow-headers': '*', 'access-control-allow-methods': 'GET, POST, PUT',
      } });
    }
    if (pathname === '/api/voice/local/transcribe') {
      expect(route.request().postDataBuffer()?.length).toBeGreaterThan(200);
      appels.dictées++;
      return route.fulfill({ headers, json: { text: dictee } });
    }
    if (pathname === '/api/voice/transcribe') {
      appels.nuage++;
      return route.fulfill({ status: 403, headers });
    }
    if (pathname === '/api/voice/tts') {
      appels.lus.push(route.request().postDataJSON().text);
      if (!voixInstallee) return route.fulfill({ status: 503, headers });
      return route.fulfill({ headers, contentType: 'audio/wav', body: wavDeRecette() });
    }
    if (pathname === '/api/chat/send') {
      const demande = route.request().postDataJSON();
      appels.envoyes.push(demande.message);
      const chunks = [
        { type: 'text', content: reponse, conversation_id: conversation.id },
        { type: 'done', conversation_id: conversation.id },
      ];
      return route.fulfill({ headers, contentType: 'text/event-stream',
        body: chunks.map((chunk) => `data: ${JSON.stringify(chunk)}\n\n`).join('') });
    }
    if (route.request().method() !== 'GET') return route.fulfill({ headers, json: {} });
    return route.fulfill({ headers, json: lectures[pathname] ?? (pathname.startsWith('/api/config/') ? {} : []) });
  });

  await page.goto('/');
  // 0.90 : le bouton du rail est devenu celui de la barre (helpers/surfaces).
  const conversations = boutonDesConversations(page);
  await expect(conversations).toBeVisible({ timeout: 15000 });
  await page.keyboard.press('Control+b');
  await frapperJusqua(page, /^Suivi des pompes/);
  await page.keyboard.press('Enter');
  const chat = page.getByTestId('prototype-chat-surface');
  await expect(chat.getByText('Les mesures sont prêtes.', { exact: true })).toBeVisible();
  return { chat, appels };
}

test('dicter, envoyer, écouter, arrêter et changer de conversation au clavier', async ({ page, baseURL }, info) => {
  const { chat, appels } = await ouvrirChat(page, baseURL!, info.outputPath('profil-fictif'));
  const champ = chat.getByRole('textbox', { name: 'Message à THÉRÈSE' });
  await expect(champ).toBeFocused();
  await page.screenshot({ path: info.outputPath('chat-initial.png'), animations: 'disabled' });
  await page.keyboard.press('Control+/');
  const raccourcis = page.getByRole('dialog', { name: 'Raccourcis clavier' });
  await expect(raccourcis.getByText('Démarrer ou arrêter la dictée locale dans le chat', { exact: true })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(raccourcis).toBeHidden();
  await expect(champ).toBeFocused();
  await page.keyboard.press('Control+Shift+F8');
  await expect(chat.getByRole('status').filter({ hasText: 'Enregistrement en cours' })).toBeVisible();
  await page.screenshot({ path: info.outputPath('dictee.png'), animations: 'disabled' });
  await page.keyboard.press('Control+Shift+F8');
  await expect(champ).toHaveValue(dictee);
  await expect(champ).toBeFocused();
  expect(appels.dictées).toBe(1);
  expect(appels.nuage).toBe(0);
  expect(appels.envoyes).toEqual([]);

  await page.keyboard.press('Enter');
  await expect(chat.getByRole('heading', { name: 'Mesures', exact: true })).toBeVisible();
  expect(appels.envoyes).toEqual([dictee]);
  expect(appels.lus).toEqual([]);
  const bulle = chat.getByTestId('chat-message-item').filter({ has: page.getByRole('heading', { name: 'Mesures', exact: true }) });
  const boutonEcouter = bulle.getByRole('button', { name: 'Écouter la réponse', exact: true });
  await expect(boutonEcouter).toBeVisible();
  await frapperJusqua(page, 'Écouter la réponse', bulle);
  await page.screenshot({ path: info.outputPath('ecouter.png'), animations: 'disabled' });
  await page.keyboard.press('Enter');
  const html = page.locator('html');
  await expect(html).toHaveAttribute('data-lectures', '1');
  const boutonArreter = bulle.getByRole('button', { name: 'Arrêter la lecture', exact: true });
  await expect(boutonArreter).toBeFocused();
  await expect(chat.getByRole('status').filter({ hasText: 'Lecture en cours' })).toBeAttached();
  await page.screenshot({ path: info.outputPath('lecture.png'), animations: 'disabled' });
  expect(appels.lus[0]).toMatch(/Mesures.*Consulte le carnet.*Pompe.*Débit.*Alpha.*12 litres/s);
  expect(appels.lus[0]).not.toMatch(/[|`#]|https:|BLOC_NON_LU/);

  await page.keyboard.press('Enter');
  await expect(html).toHaveAttribute('data-lectures-fermees', '1');
  await expect(boutonEcouter).toBeFocused();
  await expect(chat.getByRole('status').filter({ hasText: 'Lecture arrêtée' })).toBeAttached();
  await page.keyboard.press('Enter');
  await expect(html).toHaveAttribute('data-lectures', '2');
  await page.keyboard.press('Control+n');
  await expect(chat.getByRole('heading', { name: 'Nouvelle conversation', exact: true })).toBeVisible();
  await expect(html).toHaveAttribute('data-lectures-fermees', '2');
});

test('la voix locale absente donne une marche à suivre pour les deux commandes', async ({ page, baseURL }, info) => {
  const { chat, appels } = await ouvrirChat(page, baseURL!, info.outputPath('profil-fictif'), false);
  await page.screenshot({ path: info.outputPath('avant-lecture.png'), animations: 'disabled' });
  await page.keyboard.press('Control+Shift+F8');
  await expect(chat.getByRole('alert')).toContainText('Confidentialité');
  const bouton = chat.getByRole('button', { name: 'Écouter la réponse', exact: true });
  await expect(bouton).toBeVisible();
  await frapperJusqua(page, 'Écouter la réponse');
  await page.keyboard.press('Enter');
  await expect(chat.getByRole('status').filter({ hasText: 'Confidentialité' })).toBeVisible();
  await page.screenshot({ path: info.outputPath('voix-a-installer.png'), animations: 'disabled' });
  expect(appels.lus).toEqual([]);
  expect(appels.dictées).toBe(0);
  expect(appels.nuage).toBe(0);
});

test('une réponse terminée et elle seule propose la lecture locale', async ({ page, baseURL }, info) => {
  const { chat, appels } = await ouvrirChat(page, baseURL!, info.outputPath('profil-fictif'));
  await page.screenshot({ path: info.outputPath('chat-avant.png'), animations: 'disabled' });
  const reponse = chat.getByTestId('chat-message-item').filter({ hasText: 'Les mesures sont prêtes.' });
  const question = chat.getByTestId('chat-message-item').filter({ hasText: 'Comparer les courbes' });
  await expect(reponse.getByRole('button', { name: 'Écouter la réponse', exact: true })).toBeVisible();
  await expect(question.getByRole('button', { name: 'Écouter la réponse', exact: true })).toHaveCount(0);
  expect(appels.lus).toEqual([]);
});
