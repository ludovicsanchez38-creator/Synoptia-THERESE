import { expect, test, type Page } from '@playwright/test';
import { authentifierAmorcageNavigateur, BACKEND_URL, lireJetonPriveBackend } from './helpers/backend';
import { boutonDesConversations, ouvrirLeCatalogue, passerLaMiseEnRoute } from './helpers/surfaces';

async function ouvrirLesCompetences(page: Page) {
  // 0.90 : la fenêtre des capacités s'ouvre par Outils, « Tout le catalogue ».
  await ouvrirLeCatalogue(page);
  const capacites = page.getByRole('dialog', { name: 'Capacités' });
  await capacites.getByLabel('Rechercher une capacité').fill('compétences');
  await capacites.getByRole('button', { name: /^Compétences/ }).click();
  return page.getByRole('dialog', { name: 'Compétences' });
}

test.beforeEach(async ({ page, request }) => {
  await passerLaMiseEnRoute(request);
  await authentifierAmorcageNavigateur(page);
});

test('les boutons de copie et de commande laissent la première ligne lisible au clavier et au survol', async ({ page, request }) => {
  const titre = 'Rappel de Claire Rossi';
  const reponse = 'Petite précision avant que je prépare la tâche : nous sommes samedi 12 décembre 2026, donc jeudi 10 décembre est déjà passé. Je pense que tu veux dire jeudi prochain.';
  const reprise = await request.post(`${BACKEND_URL}/api/chat/cache-migration`, {
    headers: { 'X-Therese-Token': await lireJetonPriveBackend() },
    data: { conversations: [{ id: 'rappel-claire', title: titre, messages: [
      { id: 'rappel-question', role: 'user', content: 'Crée-moi une tâche : rappeler Claire Rossi jeudi 10 décembre avant midi pour la visite.' },
      { id: 'rappel-reponse', role: 'assistant', content: reponse },
    ] }] },
  });
  expect(reprise.ok()).toBe(true);
  await page.goto('/');
  await boutonDesConversations(page).click();
  await page.getByTestId('prototype-conversation-drawer').getByRole('button', { name: /^Rappel de Claire Rossi/ }).click();
  const texte = page.getByText(reponse, { exact: true });
  const bulle = page.getByTestId('chat-message-item').filter({ has: texte });
  const enregistrer = bulle.getByRole('button', { name: 'Enregistrer comme commande' });
  const copier = bulle.getByRole('button', { name: 'Copier le message' });
  await expect(texte).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  for (const [width, height] of [[800, 600], [1440, 900]]) {
    await page.setViewportSize({ width, height });
    for (const bouton of [enregistrer, copier]) {
      if (bouton === enregistrer) {
        await enregistrer.hover();
      } else {
        await page.mouse.move(0, 0);
        await enregistrer.press('Tab');
        await expect(copier).toBeFocused();
      }
      await expect(bouton.locator('..')).toHaveCSS('opacity', '1');
      // Le bloc du paragraphe peut remplir la bulle. Seules ses lignes de texte comptent.
      const zone = await bouton.boundingBox();
      if (!zone) throw new Error('Bouton hors de la conversation');
      const recouvre = await texte.evaluate((paragraphe, { x, y, width, height }) => {
        const lignes = document.createRange();
        lignes.selectNodeContents(paragraphe);
        return Array.from(lignes.getClientRects()).some(ligne =>
          ligne.left < x + width && ligne.right > x && ligne.top < y + height && ligne.bottom > y);
      }, zone);
      expect(recouvre, `${await bouton.getAttribute('aria-label')} à ${width} px`).toBe(false);
    }
  }
});

for (const [width, height] of [[1440, 900], [800, 600]]) {
  test(`les choix de la commande capturée restent visibles à ${width} × ${height}`, async ({ page, request }, testInfo) => {
    await page.setViewportSize({ width, height });
    const nom = `preparer-reunion-${testInfo.project.name}-${width}`;
    const titre = `Préparer la réunion à ${width} px`;
    const demande = 'Propose une méthode réutilisable en séparant la méthode des données de cet exemple.';
    const methode = '## Partie 1 - La méthode\n\n1. Demande les sources.\n2. Vérifie chaque décision.';
    const reponse = `Rien n’est enregistré pour l’instant.\n\n${methode}\n\n## Partie 2 - Les données de cet exemple\nMarché de Noël.`;
    const headers = { 'X-Therese-Token': await lireJetonPriveBackend() };
    const reprise = await request.post(`${BACKEND_URL}/api/chat/cache-migration`, {
      headers,
      data: { conversations: [{ id: nom, title: titre, messages: [
        { id: `${nom}-question`, role: 'user', content: demande },
        { id: `${nom}-reponse`, role: 'assistant', content: reponse },
      ] }] },
    });
    expect(reprise.ok()).toBe(true);

    await page.goto('/');
    await boutonDesConversations(page).click();
    await page.getByTestId('prototype-conversation-drawer').getByRole('button', { name: new RegExp(`^${titre}`) }).click();
    const chat = page.getByTestId('prototype-chat-surface');
    await chat.getByText('Vérifie chaque décision.', { exact: true }).hover();
    const enregistrer = chat.getByRole('button', { name: 'Enregistrer comme commande' });
    await enregistrer.click();
    const dialogue = page.getByRole('dialog', { name: 'Enregistrer comme commande' });
    const champ = dialogue.getByRole('textbox', { name: /^Nom/ });
    const annuler = dialogue.getByRole('button', { name: 'Annuler' });
    const sauvegarder = dialogue.getByRole('button', { name: 'Sauvegarder' });
    await champ.fill(nom);
    await page.screenshot({ path: testInfo.outputPath('apres-saisie-du-nom.png'), animations: 'disabled' });
    await expect(sauvegarder).toBeInViewport({ ratio: 1 });
    await expect(annuler).toBeInViewport({ ratio: 1 });

    const adresse = `${BACKEND_URL}/api/commands/user/${nom}`;
    await annuler.click();
    await expect(dialogue).toBeHidden();
    expect((await request.get(adresse, { headers })).status()).toBe(404);

    await enregistrer.click();
    await champ.fill(nom);
    const contenu = dialogue.getByRole('textbox', { name: /^Prompt \/ Contenu/ });
    await expect(contenu).toHaveValue(methode);
    await contenu.focus();
    await expect(contenu).toBeInViewport();
    await expect(sauvegarder).toBeInViewport({ ratio: 1 });
    await contenu.press('Tab');
    await expect(annuler).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(sauvegarder).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(dialogue).toBeHidden();
    const commande = await request.get(adresse, { headers });
    expect(commande.ok()).toBe(true);
    expect(await commande.json()).toMatchObject({ name: nom, content: methode, show_on_home: false });
  });
}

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
  // 0.90 : le focus revient à ce qui avait ouvert le catalogue, « Tout le
  // catalogue » dans les Outils de la barre (l'ancien « Plus d'outils »).
  await expect(page.getByRole('button', { name: 'Tout le catalogue', exact: true })).toBeFocused();
});

test('en fenêtre basse, un exemple commence par sa situation puis rend le focus à sa fiche', async ({ page }) => {
  const { width } = page.viewportSize()!;
  await page.setViewportSize({ width, height: 280 });
  await page.goto('/?prototype=conversation-canvas&scenario=today');
  const catalogue = await ouvrirLesCompetences(page);
  await expect(catalogue.getByRole('article')).toHaveCount(20);
  const essayer = catalogue.getByRole('article', { name: 'Décrire une automatisation' })
    .getByRole('button', { name: 'Essayer sur un exemple' });
  await essayer.focus();
  await expect(essayer).toBeInViewport();
  await page.keyboard.press('Enter');

  const exemple = page.getByRole('dialog', { name: 'Décrire une automatisation' });
  await expect(exemple.getByRole('heading', { name: 'Décrire une automatisation' })).toBeFocused();
  await expect(exemple.getByRole('heading', { name: 'Situation fictive' })).toBeInViewport({ ratio: 1 });
  await exemple.getByRole('button', { name: 'Retour aux compétences' }).click();
  await expect(essayer).toBeFocused();
  await expect(essayer).toBeInViewport();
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

  let repondre!: () => void;
  const reponseAutorisee = new Promise<void>((resolve) => { repondre = resolve; });
  await page.route(`${BACKEND_URL}/api/config/llm`, async (route) => {
    const reponse = await route.fetch();
    await reponseAutorisee;
    await route.fulfill({ response: reponse, json: { ...await reponse.json(), available: true } });
  });
  const commande = commandes.getByRole('button', { name: /^suivi-atelier-089/ });
  const message = page.getByTestId('chat-message-input');
  try {
    await commande.focus();
    await page.keyboard.press('Enter');
    await expect(message).toHaveValue(content);
    await expect(message).toBeDisabled();
  } finally {
    repondre();
  }
  await expect(message).toBeFocused();
  await message.fill(`/${name}`);
  await page.getByRole('button', { name: new RegExp(name, 'i') }).click();
  await expect(message).toHaveValue(content);
  const retrouvee = await request.get(adresse, { headers });
  expect(await retrouvee.json()).toMatchObject({ name, content, show_on_home: true });
});

test('réessayer au clavier permet de reprendre les exemples quand le registre répond', async ({ page }, testInfo) => {
  let tentatives = 0;
  let libererLaLecture!: () => void;
  const lectureAutorisee = new Promise<void>((resolve) => { libererLaLecture = resolve; });
  await page.route(`${BACKEND_URL}/api/skills/list`, async (route) => {
    tentatives += 1;
    if (tentatives === 3) {
      await route.fallback();
      return;
    }
    if (tentatives === 2) await lectureAutorisee;
    await route.fulfill({ status: 503, json: { detail: 'Indisponibilité fictive du registre' } });
  });

  await page.goto('/?prototype=conversation-canvas&scenario=today');
  const catalogue = await ouvrirLesCompetences(page);
  const erreur = catalogue.getByRole('alert');
  await expect(erreur).toHaveText('Les autres compétences sont indisponibles pour le moment.');
  const reessayer = catalogue.getByRole('button', { name: 'Réessayer' });
  await reessayer.focus();
  await page.keyboard.press('Enter');
  try {
    await expect(catalogue.getByRole('status')).toHaveText('Chargement des autres compétences…');
    await page.screenshot({ path: testInfo.outputPath('registre-en-cours.png') });
    await expect(reessayer).toBeFocused();
    await expect(reessayer).toBeDisabled();
    await page.keyboard.press('Enter');
  } finally {
    libererLaLecture();
  }
  await expect(erreur).toHaveText('Les autres compétences sont indisponibles pour le moment.');
  await expect(reessayer).toBeFocused();
  await expect(reessayer).toBeEnabled();
  await page.keyboard.press('Enter');
  await expect(catalogue.getByRole('article')).toHaveCount(20);

  const autres = catalogue.getByRole('group', { name: 'Autres compétences' });
  await expect(autres).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(autres.getByRole('button', { name: 'Essayer sur un exemple' }).first()).toBeFocused();
  await page.screenshot({ path: testInfo.outputPath('registre-retrouve.png') });
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Situation fictive' })).toBeVisible();
  expect(tentatives).toBe(3);
});

for (const profil of ['avec une commande', 'sans commande'] as const) {
  test(`réessayer au clavier dans Mes commandes, ${profil}`, async ({ page }, testInfo) => {
    const commande = {
      name: 'bilan-atelier', content: 'Prépare le bilan fictif de l’atelier.', description: 'Bilan mensuel',
    };
    await page.goto('/?prototype=conversation-canvas&scenario=today');
    const catalogue = await ouvrirLesCompetences(page);
    await expect(catalogue.getByRole('article')).toHaveCount(20);

    let tentatives = 0;
    let terminerLaLecture!: () => void;
    const lectureAutorisee = new Promise<void>((resolve) => { terminerLaLecture = resolve; });
    await page.route(`${BACKEND_URL}/api/commands/user`, async (route) => {
      tentatives += 1;
      if (tentatives === 3) {
        await route.fulfill({ json: profil === 'avec une commande' ? [commande] : [] });
        return;
      }
      if (tentatives === 2) await lectureAutorisee;
      await route.fulfill({ status: 503, json: { detail: 'Indisponibilité fictive des commandes' } });
    });

    await catalogue.getByRole('button', { name: 'Mes commandes' }).click();
    const commandes = page.getByRole('dialog', { name: 'Mes commandes' });
    const erreur = commandes.getByRole('alert');
    const reessayer = commandes.getByRole('button', { name: 'Réessayer' });
    await expect(erreur).toHaveText('Tes commandes sont indisponibles pour le moment.');
    await reessayer.focus();
    await page.keyboard.press('Enter');
    try {
      await expect(commandes.getByRole('status')).toHaveText('Chargement de tes commandes…');
      await page.screenshot({ path: testInfo.outputPath('commandes-en-cours.png') });
      await expect(reessayer).toBeFocused({ timeout: 2000 });
      await expect(reessayer).toBeDisabled();
      await page.keyboard.press('Enter');
    } finally {
      terminerLaLecture();
    }

    await expect(erreur).toHaveText('Tes commandes sont indisponibles pour le moment.');
    await expect(reessayer).toBeFocused();
    await expect(reessayer).toBeEnabled();
    await page.keyboard.press('Enter');

    const liste = commandes.getByRole('group', { name: 'Commandes enregistrées' });
    await expect(liste).toBeFocused();
    const suite = profil === 'avec une commande'
      ? liste.getByRole('button', { name: /^bilan-atelier/ })
      : commandes.getByRole('button', { name: 'Créer une commande' });
    if (profil === 'sans commande') {
      await expect(liste).toHaveText('Tu n’as encore enregistré aucune commande.');
    }
    await page.keyboard.press('Tab');
    await expect(suite).toBeFocused();
    await page.screenshot({ path: testInfo.outputPath('commandes-retrouvees.png') });
    expect(tentatives).toBe(3);
  });
}
