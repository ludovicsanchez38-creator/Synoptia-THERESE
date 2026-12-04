import { expect, test, type Page } from '@playwright/test';
import { authentifierAmorcageNavigateur, BACKEND_URL, lireJetonPriveBackend } from './helpers/backend';
import { passerLaMiseEnRoute } from './helpers/surfaces';

async function ouvrirLesCompetences(page: Page) {
  await page.getByRole('button', { name: 'Plus d’outils' }).click();
  const capacites = page.getByRole('dialog', { name: 'Capacités' });
  await capacites.getByLabel('Rechercher une capacité').fill('compétences');
  await capacites.getByRole('button', { name: /^Compétences/ }).click();
  return page.getByRole('dialog', { name: 'Compétences' });
}

test.beforeEach(async ({ page, request }) => {
  await passerLaMiseEnRoute(request);
  await authentifierAmorcageNavigateur(page);
});

test('le bouton Fermer tient dans la palette de recherche et rend le focus', async ({ page }, testInfo) => {
  await page.goto('/?prototype=conversation-canvas&scenario=today');
  const recherche = page.getByRole('button', { name: /^Rechercher/ });
  await recherche.click();
  const palette = page.getByRole('dialog', { name: 'Rechercher une commande, une capacité ou une donnée' });
  const champ = palette.getByRole('combobox');
  const fermer = palette.getByRole('button', { name: 'Fermer', exact: true });
  await expect(champ).toBeFocused();
  await expect(palette.locator('..')).toHaveCSS('opacity', '1');
  await page.screenshot({ path: testInfo.outputPath('palette-recherche.png') });

  // Un bouton rogné par le dialogue peut rester visible au sens de Playwright.
  const cadre = (await palette.boundingBox())!;
  const bouton = (await fermer.boundingBox())!;
  expect(bouton.x + bouton.width).toBeLessThan(cadre.x + cadre.width);

  await champ.press('Tab');
  await expect(fermer).toBeFocused();
  await fermer.press('Enter');
  await expect(recherche).toBeFocused();
  await recherche.click();
  await fermer.click();
  await expect(recherche).toBeFocused();
});

test('q4 et q5 : registre livré et brouillon de relance modifiable hors ligne', async ({ page, baseURL }, testInfo) => {
  await page.goto('/?prototype=conversation-canvas&scenario=today');
  const catalogue = await ouvrirLesCompetences(page);
  await expect(catalogue.getByRole('article')).toHaveCount(20);
  const relance = catalogue.getByRole('article').first();
  await expect(relance).toHaveAccessibleName('Préparer une relance');
  const essayer = relance.getByRole('button', { name: 'Essayer sur un exemple' });
  await expect(page.locator('[aria-labelledby="capability-center-title"]')).toHaveCount(0);
  await page.screenshot({ path: testInfo.outputPath('apres-catalogue.png') });

  // Le serveur Vite représente les ressources embarquées dans l’application.
  // Une panne du moteur ou d’un service externe ne doit pas bloquer l’exemple.
  const origineInterface = new URL(baseURL!).origin;
  const requetesHorsInterface: string[] = [];
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url());
    if (url.origin === origineInterface) return route.continue();
    requetesHorsInterface.push(url.pathname);
    return route.abort();
  });
  await essayer.click();
  const exemple = page.getByRole('dialog', { name: 'Préparer une relance' });
  await expect(exemple.getByRole('heading', { name: 'Préparer une relance' })).toBeFocused();
  await expect(exemple.getByText('Situation fictive')).toBeVisible();
  const brouillon = exemple.getByRole('textbox', { name: 'Brouillon de relance' });
  await expect(brouillon).toHaveValue(/Objet : Un retour sur le devis DEV-042/);
  await brouillon.fill('Bonjour Camille, merci de me répondre jeudi.');
  await expect(brouillon).toHaveValue('Bonjour Camille, merci de me répondre jeudi.');
  await expect(exemple.getByRole('button', { name: /envoyer/i })).toHaveCount(0);
  await page.screenshot({ path: testInfo.outputPath('apres-brouillon-modifie.png') });

  await exemple.getByRole('button', { name: 'Retour aux compétences' }).click();
  await expect(essayer).toBeFocused();
  await essayer.click();
  await expect(brouillon).toHaveValue('Bonjour Camille, merci de me répondre jeudi.');
  await exemple.getByRole('button', { name: 'Retour aux compétences' }).click();
  await catalogue.getByRole('article', { name: 'Préparer un document PDF' }).getByRole('button').click();
  await expect(page.getByRole('dialog', { name: 'Préparer un document PDF' })).toContainText('Programme de la visite');
  expect(requetesHorsInterface.filter((chemin) => /\/api\/(chat|email|skills)/.test(chemin))).toEqual([]);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('button', { name: 'Plus d’outils' })).toBeFocused();
});

test('q4 : une commande existante garde son nom, son texte et son raccourci', async ({ page, request }) => {
  const name = 'suivi-atelier-089';
  const content = 'Prépare le suivi mensuel fictif de l’atelier.';
  const headers = { 'X-Therese-Token': await lireJetonPriveBackend() };
  const creation = await request.post(`${BACKEND_URL}/api/commands/user`, {
    headers,
    data: { name, content, description: 'Suivi mensuel fictif', show_on_home: true },
  });
  const adresse = `${BACKEND_URL}/api/commands/user/${name}`;
  if (creation.status() === 409) {
    // Une relance du test peut retrouver sa propre commande.
    const existante = await request.get(adresse, { headers });
    expect(await existante.json()).toMatchObject({ name, content });
  } else {
    expect(creation.status()).toBe(201);
  }

  await page.route(`${BACKEND_URL}/api/config/llm`, async (route) => {
    const reponse = await route.fetch();
    await route.fulfill({ response: reponse, json: { ...await reponse.json(), available: true } });
  });
  await page.goto('/?prototype=conversation-canvas&scenario=today');
  const catalogue = await ouvrirLesCompetences(page);
  await expect(catalogue.getByRole('button', { name: 'Créer une commande' })).toHaveCount(0);
  await catalogue.getByRole('button', { name: 'Mes commandes' }).click();
  const commandes = page.getByRole('dialog', { name: 'Mes commandes' });
  await commandes.getByRole('button', { name: 'Créer une commande' }).click();
  const formulaire = page.getByRole('dialog', { name: 'Enregistrer comme commande' });
  await expect(formulaire.getByRole('heading', { name: 'Créer une commande' })).toBeVisible();
  await formulaire.getByRole('button', { name: 'Fermer la commande' }).click();
  await ouvrirLesCompetences(page);
  await catalogue.getByRole('button', { name: 'Mes commandes' }).click();
  await commandes.getByRole('button', { name: /^suivi-atelier-089/ }).click();
  const message = page.getByTestId('chat-message-input');
  await expect(message).toHaveValue(content);
  await message.fill(`/${name}`);
  await page.getByRole('button', { name: new RegExp(name, 'i') }).click();
  await expect(message).toHaveValue(content);
  const retrouvee = await request.get(adresse, { headers });
  expect(await retrouvee.json()).toMatchObject({ name, content, show_on_home: true });
});
