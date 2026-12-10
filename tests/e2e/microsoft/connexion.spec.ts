import { expect, test, type Locator, type Page, type TestInfo } from '@playwright/test';

import { BACKEND_URL } from '../stories/helpers/backend';
import { ouvrirLApplication } from '../stories/helpers/surfaces';

const APPLICATION = '3a8dea93-645a-47cd-a3f0-4a28f620bd42';
const APPLICATION_COMMUNE = '38a72d92-ea63-4c62-9e83-0422ea1d5932';
const ORGANISATION = '19253739-f98e-42d7-82dc-c5c9d37dce3a';
const ORGANISATION_INCONNUE = 'd8418611-6586-41fc-9e29-861aafa42923';

async function tabulerJusquA(page: Page, cible: Locator) {
  await expect(cible).toBeVisible();
  for (let tabulations = 0; tabulations < 60; tabulations++) {
    if (await cible.evaluate((element) => element === document.activeElement)) return;
    await page.keyboard.press('Tab');
  }
  await expect(cible).toBeFocused();
}

async function activer(page: Page, cible: Locator) {
  await tabulerJusquA(page, cible);
  await page.keyboard.press('Enter');
}

function assistant(page: Page) {
  return page.getByRole('dialog', { name: 'Configurer un compte' });
}

async function preparerConnexion(
  page: Page,
  { application = APPLICATION, organisation, info }: { application?: string; organisation?: string; info?: TestInfo } = {},
) {
  const dialogue = assistant(page);
  await activer(page, page.getByTestId('email-panel').getByRole('button', { name: 'Configurer un compte' }));
  await activer(page, dialogue.getByRole('button', { name: /Microsoft 365 et Outlook.com/ }));
  await tabulerJusquA(page, dialogue.getByRole('textbox', { name: 'ID d’application (client)' }));
  await page.keyboard.type(application);
  if (info) await page.screenshot({ path: info.outputPath('formulaire.png') });
  if (organisation) {
    await tabulerJusquA(page, dialogue.getByRole('textbox', { name: 'Identifiant d’organisation (facultatif)' }));
    await page.keyboard.type(organisation);
  }
}

async function ouvrirMicrosoft(page: Page, choix: string) {
  const onglet = page.context().waitForEvent('page');
  await activer(page, assistant(page).getByRole('button', { name: 'Ouvrir la connexion Microsoft' }));
  const microsoft = await onglet;
  await expect(microsoft.getByRole('heading', { name: 'Autorisation Microsoft de test' })).toBeVisible();
  await activer(microsoft, microsoft.getByRole('button', { name: choix, exact: true }));
  await expect(microsoft.getByRole('heading', { name: /Connexion Microsoft (réussie|interrompue)/ })).toBeVisible();
  await microsoft.close();
  await page.bringToFront();
}

async function verifierDiagnostic(page: Page, info: TestInfo, code: string, raison: RegExp, action: RegExp) {
  const dialogue = assistant(page);
  const diagnostic = dialogue.getByRole('alert');
  await expect(diagnostic).toContainText(code);
  await expect(diagnostic).toContainText(raison);
  await expect(diagnostic).toContainText(action);
  await activer(page, dialogue.getByRole('button', { name: 'Copier le diagnostic' }));
  await expect(dialogue.getByText('Diagnostic copié.')).toBeVisible();

  await dialogue.evaluate((element) => {
    const destination = document.createElement('textarea');
    destination.setAttribute('aria-label', 'Diagnostic collé');
    element.append(destination);
    destination.focus();
  });
  const destination = dialogue.getByRole('textbox', { name: 'Diagnostic collé' });
  await expect(destination).toBeFocused();
  await page.keyboard.press('Control+v');
  await expect(destination).toHaveValue(await diagnostic.innerText());
  const copie = await destination.inputValue();
  await destination.evaluate((element) => element.remove());
  expect(copie).not.toMatch(/https?:\/\/|acces-microsoft-fictif|renouvellement-microsoft-fictif/);
  await page.screenshot({ path: info.outputPath('diagnostic.png') });
}

test.beforeEach(async ({ page, context, request, baseURL, browserName }) => {
  // Chromium sans fenêtre exige cette autorisation pour écrire dans le presse-papiers.
  if (browserName === 'chromium') {
    await context.grantPermissions(['clipboard-write'], { origin: baseURL });
  }
  await context.route('**/*', (route) => {
    const origine = new URL(route.request().url()).origin;
    return origine === baseURL || origine === BACKEND_URL ? route.continue() : route.abort();
  });
  await context.route('https://login.microsoftonline.com/**', async (route) => {
    const url = new URL(route.request().url());
    const reponse = await route.fetch({
      url: `${BACKEND_URL}/double-microsoft${url.pathname}${url.search}`,
      maxRedirects: 0,
    });
    await route.fulfill({ response: reponse });
  });
  await ouvrirLApplication(page, request);
  await page.keyboard.press('Control+e');
});

test('fait comprendre le refus AADSTS50194 et permet de le copier', async ({ page }, info) => {
  await preparerConnexion(page);
  await ouvrirMicrosoft(page, 'Revenir dans THÉRÈSE');
  await verifierDiagnostic(page, info, 'AADSTS50194', /réservée à une seule organisation/, /Renseigne l’identifiant/);
});

test('fait comprendre le refus de consentement et permet de le copier', async ({ page }, info) => {
  await preparerConnexion(page, { application: APPLICATION_COMMUNE });
  await ouvrirMicrosoft(page, 'Refuser');
  await verifierDiagnostic(page, info, 'AADSTS65004', /consentement Microsoft a été refusé/, /Relance la connexion/);
});

test('signale une organisation introuvable avant de quitter THÉRÈSE', async ({ page, context }, info) => {
  await preparerConnexion(page, { organisation: ORGANISATION_INCONNUE });
  await activer(page, assistant(page).getByRole('button', { name: 'Ouvrir la connexion Microsoft' }));
  await verifierDiagnostic(page, info, 'AADSTS90002', /ne trouve pas cette organisation/, /Vérifie l’identifiant/);
  expect(context.pages()).toEqual([page]);
});

test('garde la saisie quand Microsoft affiche AADSTS50194 sans renvoyer le formulaire', async ({ page, context }) => {
  await preparerConnexion(page);
  const onglet = context.waitForEvent('page');
  const dialogue = assistant(page);
  await activer(page, dialogue.getByRole('button', { name: 'Ouvrir la connexion Microsoft' }));
  const microsoft = await onglet;
  await expect(microsoft.getByText('AADSTS50194')).toBeVisible();
  await microsoft.close();
  await page.bringToFront();
  await expect(dialogue.getByText(/Si Microsoft affiche AADSTS50194/)).toBeVisible();
  await activer(page, dialogue.getByRole('button', { name: 'Modifier les identifiants' }));
  await expect(dialogue.getByRole('textbox', { name: 'ID d’application (client)' })).toHaveValue(APPLICATION);
});

test('connecte le courrier et l’agenda de l’organisation du premier coup', async ({ page }, info) => {
  const accueil = page.getByTestId('today-dashboard-card');
  const messagerieAbsente = accueil.getByText('Messagerie non branchée');
  await expect(messagerieAbsente).toBeVisible();
  await preparerConnexion(page, { organisation: ORGANISATION, info });
  await ouvrirMicrosoft(page, 'Accepter');
  const dialogue = assistant(page);
  await expect(dialogue.getByRole('status')).toContainText('Compte connecté. camille@entreprise.example');
  await page.screenshot({ path: info.outputPath('compte-connecte.png') });
  await expect(dialogue.getByRole('button', { name: 'Terminer' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(dialogue).toBeHidden();
  await expect(page.getByTestId('email-panel').getByText('Courriel de bienvenue Microsoft')).toBeVisible();
  await page.screenshot({ path: info.outputPath('courrier.png') });
  await page.keyboard.press('Control+Shift+C');
  await expect(page.getByTestId('calendar-panel').getByRole('option', { name: 'Agenda de Camille' })).toBeAttached();
  await expect(accueil).toBeVisible();
  await expect(messagerieAbsente).toBeHidden();
  await page.screenshot({ path: info.outputPath('agenda.png') });
});
