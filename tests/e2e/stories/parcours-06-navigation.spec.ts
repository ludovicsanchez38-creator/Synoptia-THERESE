/**
 * Parcours 06 - Navigation
 *
 * Scénario : ouvrir le tiroir des conversations, chercher, en créer une,
 *            ouvrir puis fermer les réglages, et vérifier que la coque tient.
 *
 * User Stories : US-018, US-023, US-700
 *
 * Réécrit le 01/09/2026. Ces tests visaient la barre latérale de l'ancienne
 * coque (`sidebar`, `sidebar-search-input`, `sidebar-new-conversation-btn`) et
 * le bouton de réglages de l'en-tête de chat (`settings-btn`). La coque
 * conversationnelle ne monte plus aucun des deux : les conversations vivent
 * dans un tiroir (`prototype-conversation-drawer`), les réglages sont une
 * modale ouverte par le registre d'actions.
 *
 * Le raccourci clavier garde son propre test : c'est la seule chose que le
 * registre ne prouve pas.
 */

import { expect, test } from '@playwright/test';

import { BACKEND_URL, lireJetonPriveBackend } from './helpers/backend';
import { fermerLaSurface, ouvrirLApplication, ouvrirLaSurface } from './helpers/surfaces';

/** Le tiroir des conversations, ouvert. */
async function ouvrirLeTiroir(page: import('@playwright/test').Page) {
  await ouvrirLaSurface(page, 'conversations.toggle');
  const tiroir = page.getByTestId('prototype-conversation-drawer');
  await expect(tiroir).toBeVisible({ timeout: 10000 });
  return tiroir;
}

test.describe('Parcours 06 - Navigation', () => {
  test.beforeEach(async ({ page, request }) => {
    await ouvrirLApplication(page, request);
  });

  test('US-700.HP : le raccourci clavier ouvre le tiroir des conversations', async ({ page }) => {
    // Le seul test qui éprouve le CHEMIN plutôt que la destination. Le
    // modificateur suit la plateforme, comme le hook de l'application, et le
    // focus doit quitter le composeur : `useKeyboardShortcuts` ignore les
    // raccourcis pendant une saisie.
    await page.locator('body').click({ position: { x: 5, y: 5 } });
    const modificateur = process.platform === 'darwin' ? 'Meta' : 'Control';
    await page.keyboard.press(`${modificateur}+b`);

    await expect(page.getByTestId('prototype-conversation-drawer')).toBeVisible({
      timeout: 10000,
    });
  });

  test('US-700.HP : le tiroir liste les conversations', async ({ page }) => {
    await ouvrirLeTiroir(page);
    await expect(page.getByTestId('prototype-conversation-list')).toBeVisible({
      timeout: 10000,
    });
  });

  test('US-023.HP : le champ de recherche du tiroir accepte une saisie', async ({ page }) => {
    const tiroir = await ouvrirLeTiroir(page);
    const recherche = tiroir.getByPlaceholder(/rechercher/i);
    await expect(recherche).toBeVisible({ timeout: 10000 });

    await recherche.fill('recherche test');
    await expect(recherche).toHaveValue('recherche test');
  });

  test('US-018.HP : « Nouvelle conversation » mène au composeur', async ({ page, request }, infos) => {
    // Un fil homonyme doit être visible dans l’historique avant de cliquer.
    const id = `navigation-nouvelle-conversation-${infos.project.name}`;
    const reprise = await request.post(`${BACKEND_URL}/api/chat/cache-migration`, {
      headers: { 'X-Therese-Token': await lireJetonPriveBackend() },
      data: {
        conversations: [{
          id,
          title: 'Nouvelle conversation',
          messages: [{ id: `${id}-message`, role: 'user', content: 'Préparer la réunion.' }],
        }],
      },
    });
    await expect(reprise).toBeOK();
    await page.reload();

    const tiroir = await ouvrirLeTiroir(page);
    const menuDuFil = tiroir.getByTestId('prototype-conversation-list')
      .locator(`[aria-controls="conversation-menu-${id}"]`);
    await expect(menuDuFil).toHaveAccessibleName('Actions pour Nouvelle conversation');
    await tiroir.getByRole('button', { name: 'Nouvelle conversation', exact: true }).click();

    await expect(tiroir).toBeHidden();
    await expect(page.getByTestId('chat-message-input')).toBeVisible({ timeout: 10000 });
  });

  test('Fichiers en pleine page retire du clavier les accords du fil masqué', async ({ page }) => {
    await page.route('**/api/chat/conversations/*/confirmations', route => route.fulfill({
      json: { confirmations: [{
        confirmation_id: 'recherche-bilan',
        tool_name: 'atelier__search_files',
        arguments: { pattern: 'bilan.md' },
      }] },
    }));
    await page.setViewportSize({ width: 1440, height: 900 });
    const tiroir = await ouvrirLeTiroir(page);
    await tiroir.getByRole('button', { name: 'Nouvelle conversation', exact: true }).click();
    const pile = page.getByTestId('pile-de-cartes');
    const confirmer = pile.getByRole('button', { name: 'Confirmer', exact: true });
    await expect(confirmer).toBeEnabled();
    const fichiers = page.getByRole('group', { name: 'Vues' }).getByRole('button', { name: 'Fichiers' });
    await fichiers.click();
    const volet = page.getByTestId('volet-de-vue');
    await expect(volet).toBeVisible();
    await expect(confirmer).toBeVisible();
    await volet.getByRole('button', { name: /Agrandir/ }).click();
    await expect(pile.getByRole('button')).toHaveCount(0);
    await volet.getByRole('button', { name: /Réduire/ }).click();
    await expect(confirmer).toBeVisible();
    await page.setViewportSize({ width: 800, height: 600 });
    await expect(volet).toBeVisible();
    await expect(pile.getByRole('button')).toHaveCount(0);
    await fichiers.click();
    await expect(pile.getByText('bilan.md', { exact: true })).toBeVisible();
    await expect(confirmer).toBeEnabled();
  });

  test('L’ouverture directe sur le chat laisse le lien vers Mémoire ouvrir sa vue', async ({ page }) => {
    await ouvrirLaSurface(page, 'settings.open');
    const réglages = page.getByTestId('settings-modal');
    await réglages.getByText('Mode Contributeur', { exact: true }).click();
    await réglages.getByRole('tab', { name: 'Avancé', exact: true }).click();
    await réglages.getByRole('button', { name: 'Comportement au lancement' }).click();
    const lancement = réglages.getByRole('switch', { name: 'Ouvrir sur le chat directement' });
    await lancement.click();
    await expect(lancement).toBeChecked();

    await page.goto('/?view=memory');
    await expect(page.getByTestId('memory-panel')).toBeVisible();
    await expect(page.getByTestId('chat-message-input')).toBeHidden();
  });

  test('US-023.HP : une recherche sans correspondance vide la liste', async ({ page }) => {
    const tiroir = await ouvrirLeTiroir(page);
    const recherche = tiroir.getByPlaceholder(/rechercher/i);
    await recherche.fill('zzz_terme_impossible_xyz');

    // La garantie porte sur le RÉSULTAT du filtre, pas sur la présence d'un
    // message : une liste qui ne bouge pas serait un filtre qui ne filtre pas.
    await expect(async () => {
      const restantes = await tiroir.getByRole('button', { name: /^Actions pour /i }).count();
      expect(restantes).toBe(0);
    }).toPass({ timeout: 8000 });
  });

  test('US-023.HP : vider la recherche restaure la liste', async ({ page }) => {
    const tiroir = await ouvrirLeTiroir(page);
    const recherche = tiroir.getByPlaceholder(/rechercher/i);

    await recherche.fill('zzz_terme_impossible_xyz');
    await recherche.fill('');

    await expect(page.getByTestId('prototype-conversation-list')).toBeVisible({
      timeout: 8000,
    });
  });

  test('US-700.HP : la coque survit à l’ouverture et à la fermeture des réglages', async ({
    page,
  }) => {
    const coque = page.getByTestId('app-main');
    await expect(coque).toBeVisible({ timeout: 15000 });

    await ouvrirLaSurface(page, 'settings.open');
    await expect(page.getByTestId('settings-modal')).toBeVisible({ timeout: 8000 });

    await page.getByTestId('settings-close-btn').click();
    await expect(page.getByTestId('settings-modal')).not.toBeVisible({ timeout: 5000 });

    await expect(coque).toBeVisible();
  });

  test('US-700.HP : parcours complet — tiroir, recherche, conversation, réglages', async ({
    page,
  }) => {
    const tiroir = await ouvrirLeTiroir(page);

    const recherche = tiroir.getByPlaceholder(/rechercher/i);
    await recherche.fill('test');
    await recherche.fill('');

    await tiroir.getByRole('button', { name: 'Nouvelle conversation', exact: true }).click();
    await expect(page.getByTestId('chat-message-input')).toBeVisible({ timeout: 10000 });

    await ouvrirLaSurface(page, 'settings.open');
    await expect(page.getByTestId('settings-modal')).toBeVisible({ timeout: 8000 });
    await fermerLaSurface(page);
    await expect(page.getByTestId('settings-modal')).not.toBeVisible({ timeout: 5000 });

    await expect(page.getByTestId('app-main')).toBeVisible();
    await expect(page.getByTestId('chat-message-input')).toBeVisible();
  });
});

for (const largeur of [375, 540, 1280]) {
  test(`j-defauts-023 : la marque et l’état du moteur restent lisibles à ${largeur} px`, async ({ page }, infos) => {
    await page.setViewportSize({ width: largeur, height: 800 });
    const reponses: Record<string, unknown> = {
      '/health': { status: 'ok', version: 'recette' },
      '/api/auth/token': { token: 'jeton-fictif-de-recette' },
      '/api/config/stats': { data_dir: '/profil-fictif' },
      '/api/config/onboarding-complete': { completed: true },
      '/api/config/profile': { name: 'Louis Terrain', display_name: 'Louis' },
      '/api/config/preferences': { preferences: {} },
      '/api/processing-tasks': { traitements: [] },
    };
    await page.route(`${BACKEND_URL}/**`, async (route) => {
      const { pathname } = new URL(route.request().url());
      await route.fulfill({ json: reponses[pathname] ?? [], headers: { 'access-control-allow-origin': '*' } });
    });
    await page.goto('/?view=crm');
    // 0.90 : Clients s'ouvre dans le volet, sous un seul en-tête ; Pipeline y
    // est le premier onglet de la rangée, plus un titre à part.
    await expect(page.getByRole('tab', { name: 'Pipeline', selected: true })).toBeVisible({ timeout: 15000 });

    const barre = page.getByRole('banner');
    const marque = barre.getByText('THÉRÈSE', { exact: true });
    const pastille = barre.getByTestId('etat-connexion-coque');
    const etat = pastille.getByRole('status');
    const recherche = barre.getByRole('button', { name: /^Rechercher/ });
    await expect(marque).toBeVisible();
    await expect(etat).toHaveText('Moteur actif');
    await expect(etat).toBeVisible();
    await page.evaluate(() => document.fonts.ready);

    if (largeur === 375) {
      await infos.attach('barre-375', { body: await barre.screenshot({ animations: 'disabled' }), contentType: 'image/png' });
    }

    const boiteMarque = (await marque.boundingBox())!;
    const boitePastille = (await pastille.boundingBox())!;
    const espace = await etat.evaluate((element) => ({ visible: element.clientWidth, occupe: element.scrollWidth }));
    await infos.attach('mesures', {
      body: JSON.stringify({ marque: boiteMarque, pastille: boitePastille, espace }),
      contentType: 'application/json',
    });
    expect(
      boiteMarque.x + boiteMarque.width <= boitePastille.x || boiteMarque.y + boiteMarque.height <= boitePastille.y,
      `Marque ${JSON.stringify(boiteMarque)} et pastille ${JSON.stringify(boitePastille)}`,
    ).toBe(true);
    expect(espace.occupe, 'Le libellé et l’icône du moteur tiennent dans la pastille').toBeLessThanOrEqual(espace.visible);
    // 0.90 : Travaux et Contrôle des données ont quitté l'en-tête pour le bas
    // de la barre de gauche (choix de Ludo du 05/12) ; ils restent visibles.
    const navigation = page.getByRole('navigation', { name: 'Navigation principale' });
    await expect(navigation.getByRole('button', { name: 'Contrôle des données' })).toBeInViewport({ ratio: 1 });
    await expect(navigation.getByRole('button', { name: /^Travaux/ })).toBeInViewport({ ratio: 1 });
    await expect(recherche).toBeInViewport({ ratio: 1 });
    await recherche.click();
    await expect(page.getByRole('dialog', { name: /recherch/i })).toBeVisible();
  });
}
