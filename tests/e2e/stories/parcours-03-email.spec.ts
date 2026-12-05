/**
 * Parcours 03 - Email
 *
 * Scénario : ouvrir la surface email -> sans compte, un état vide propose
 *            « Configurer un compte », qui ouvre l'assistant -> les options
 *            Gmail OAuth et SMTP mènent chacune à leur étape.
 *
 * B-1436 (25/09/2026, décision déléguée par Ludo) : l'assistant ne s'ouvre
 * plus d'office à l'arrivée sur la surface ; il s'ouvre au geste.
 *
 * User Stories : US-111, US-112, US-113
 *
 * Réécrit le 02/09/2026. Sept des huit tests faisaient `page.goto('/')` puis
 * attendaient quinze secondes l'assistant « Configuration Email » SANS jamais
 * ouvrir la surface email : cet assistant vit à l'intérieur du panneau
 * (`EmailPanel`), il ne s'affiche pas sur la coque d'accueil. Seul le premier
 * test ouvrait la surface, et lui seul passait. Les sélecteurs sont désormais
 * ancrés au dialogue de l'assistant plutôt qu'à la page entière : sur la coque,
 * « gmail », « smtp » ou « fermer » se trouvent à plusieurs endroits.
 */

import { test, expect } from '@playwright/test';

import { ouvrirLApplication, ouvrirLaSurface } from './helpers/surfaces';

/** L'assistant de connexion, tel que le panneau email le monte : depuis les
 *  personas 0.90, il porte le nom du bouton qui l'ouvre. */
function assistant(page: import('@playwright/test').Page) {
  return page.getByRole('dialog', { name: 'Configurer un compte' });
}

/** B-1436 : l'assistant s'ouvre par « Configurer un compte ». */
async function ouvrirLAssistant(page: import('@playwright/test').Page) {
  await page.getByTestId('email-panel').getByRole('button', { name: 'Configurer un compte' }).click();
  await expect(assistant(page)).toBeVisible({ timeout: 15000 });
  return assistant(page);
}

test.describe('Parcours 03 - Email', () => {
  test.beforeEach(async ({ page, request }) => {
    // App.tsx interroge le backend, pas le stockage local : sur la base
    // jetable des E2E l'assistant de mise en route recouvrait chaque surface.
    await ouvrirLApplication(page, request);
    // `?panel=crm` et `?panel=email` ne sont plus reconnus : le lien profond
    // n'accepte que `board` et `atelier`. La surface s'ouvre par son action
    // de registre, qui ne depend d'aucun parametre d'URL.
    await ouvrirLaSurface(page, 'email.open');
    await expect(page.getByTestId('email-panel')).toBeVisible({ timeout: 15000 });
  });

  test("US-111.HP : la surface email s'ouvre par son action de registre", async ({ page }) => {
    await expect(page.getByTestId('email-panel')).toBeVisible();
  });

  test("US-112.HP : sans compte, l'état vide propose de configurer, et le geste ouvre l'assistant", async ({
    page,
  }) => {
    // La base jetable des E2E est vierge : aucun compte. B-1436 : l'assistant
    // ne s'ouvre plus seul ; l'état vide le propose.
    await expect(page.getByTestId('email-panel').getByText('Aucun compte email configuré')).toBeVisible({ timeout: 15000 });
    await expect(assistant(page)).toHaveCount(0);
    await ouvrirLAssistant(page);
  });

  test('US-112.HP : l\'assistant porte le nom du bouton qui l\'ouvre', async ({ page }) => {
    await ouvrirLAssistant(page);
    await expect(
      assistant(page).getByRole('heading', { name: 'Configurer un compte' }),
    ).toBeVisible({ timeout: 15000 });
    await expect(assistant(page).getByText('Choix du mode de connexion')).toBeVisible();
    await expect(assistant(page).getByText(/Étape 1 sur 4/)).toHaveCount(0);
  });

  test("US-113.HP : l'assistant propose l'option Gmail OAuth", async ({ page }) => {
    await ouvrirLAssistant(page);
    await expect(assistant(page).getByRole('button', { name: /Gmail OAuth/ })).toBeVisible({
      timeout: 15000,
    });
  });

  test("US-113.HP : l'assistant propose l'option SMTP classique", async ({ page }) => {
    await ouvrirLAssistant(page);
    await expect(
      assistant(page).getByRole('button', { name: /SMTP \/ IMAP classique/ }),
    ).toBeVisible({ timeout: 15000 });
  });

  test("US-112.HP : l'assistant a un bouton de fermeture fonctionnel", async ({ page }) => {
    const dialogue = await ouvrirLAssistant(page);

    await dialogue.getByRole('button', { name: 'Fermer', exact: true }).click();

    await expect(dialogue).not.toBeVisible({ timeout: 5000 });
  });

  test("US-113.HP : selectionner Gmail mene a l'etape suivante de l'assistant", async ({ page }) => {
    const dialogue = await ouvrirLAssistant(page);
    await dialogue.getByRole('button', { name: /Gmail OAuth/ }).click();

    // Le parcours Gmail compte quatre étapes. Avec des identifiants repris du
    // serveur MCP Google Workspace il saute directement à la quatrième : les
    // deux sont des « étapes suivantes » valides, l'étape 1 ne l'est pas.
    await expect(dialogue.getByText(/Étape (2|4) sur 4/)).toBeVisible({ timeout: 5000 });
  });

  test("US-113.HP : selectionner SMTP mene a l'etape de configuration SMTP", async ({ page }) => {
    const dialogue = await ouvrirLAssistant(page);
    await dialogue.getByRole('button', { name: /SMTP \/ IMAP classique/ }).click();

    // Le parcours SMTP n'en compte que deux : le compteur le dit lui-même.
    await expect(dialogue.getByText('Étape 2 sur 2')).toBeVisible({ timeout: 5000 });
  });
});

test('n-B-060 : rédiger un e-mail et vérifier le poids des pièces jointes', async ({ page, request }) => {
  await page.route('**/api/email/auth/status', route => route.fulfill({
    json: {
      connected: true,
      accounts: [{ id: 'compte-factice', email: 'test@example.fr', provider: 'gmail' }],
    },
  }));
  await page.route('**/api/email/labels?**', route => route.fulfill({ json: [] }));
  await page.route('**/api/email/messages?**', route => route.fulfill({
    json: { messages: [], resultSizeEstimate: 0 },
  }));
  await ouvrirLApplication(page, request);
  await ouvrirLaSurface(page, 'email.open');

  // 0.90, lot 4 : un seul style de « Nouveau », qui dit ce qu'il crée.
  await page.getByTestId('email-panel').getByRole('button', { name: 'Nouveau message', exact: true }).click();
  // Q1 des personas (Ludo, 05/12) : un seul endroit pour écrire, l'onglet
  // Rédaction, qui garde le formulaire d'envoi de la 0.89.
  await expect(page.getByRole('tab', { name: 'Rédaction', selected: true })).toBeVisible();
  const panneau = page.getByRole('tabpanel', { name: 'Rédaction' });
  await expect(panneau.getByRole('heading', { name: 'Nouveau message' })).toBeVisible();
  await expect(panneau.getByRole('button', { name: 'Envoyer', exact: true })).toBeEnabled();
  await expect(panneau.getByRole('button', { name: 'Sauvegarder brouillon' })).toBeEnabled();
  await expect(panneau.getByRole('button', { name: 'Joindre des fichiers', exact: true })).toBeEnabled();
  await panneau.getByLabel('Joindre des fichiers', { exact: true }).setInputFiles([
    { name: 'devis.txt', mimeType: 'text/plain', buffer: Buffer.from('devis') },
    { name: 'annexe.txt', mimeType: 'text/plain', buffer: Buffer.from('annexe') },
  ]);
  await expect(panneau.getByRole('status', { name: 'Poids total des pièces jointes' })).toHaveText(/11 o/);
  await panneau.getByRole('button', { name: 'Retirer annexe.txt' }).click();
  await expect(panneau.getByRole('status', { name: 'Poids total des pièces jointes' })).toHaveText(/5 o/);
});

for (const fournisseur of ['microsoft', 'imap']) {
  test(`j-microsoft-004 : lire l’objet entier à 900 px sur ${fournisseur}`, async ({ page, request }, info) => {
    await page.setViewportSize({ width: 900, height: 900 });
    const sujet = fournisseur === 'microsoft'
      ? 'Rendez-vous bibliothèque'
      : 'Dossier POMPECIRCULATION20261201SUIVIMONTAGE';
    const adresse = 'camille.suivi.rendezvous@example.test';
    const corps = 'Le rendez-vous est confirmé.';
    const date = '2026-11-30T18:00:00Z';
    await page.route('**/api/email/auth/status', route => route.fulfill({ json: {
      connected: true,
      accounts: [{ id: 'compte-factice', email: 'boite@example.test', provider: fournisseur }],
    } }));
    await page.route('**/api/email/labels?**', route => route.fulfill({ json: [] }));
    await page.route('**/api/email/messages?**', route => route.fulfill({ json: {
      messages: [{ id: 'message-factice', subject: sujet, from: `Camille <${adresse}>`, date, is_read: true }],
    } }));
    await page.route('**/api/email/messages/message-factice?**', route => route.fulfill({ json: {
      id: 'message-factice', subject: sujet, from_email: adresse, date, body_plain: corps, reply_to_emails: [],
    } }));
    await page.route('**/api/email/messages/message-factice/classify?**', route => route.fulfill({ json: {
      priority: 'medium', score: 60,
    } }));

    await ouvrirLApplication(page, request);
    await ouvrirLaSurface(page, 'email.open');
    const panneau = page.getByTestId('email-panel');
    const ligne = panneau.getByRole('button').filter({ hasText: sujet });
    await expect(ligne).toContainText('Important');
    await ligne.click();
    await expect(panneau.getByText(corps)).toBeVisible();
    const titre = panneau.getByRole('heading', { name: sujet, exact: true });
    await expect(titre.locator('..').getByText('Important', { exact: true })).toBeVisible();
    await panneau.screenshot({ path: info.outputPath('volet-lecture.png'), animations: 'disabled' });

    for (const [libelle, texte] of [['Objet', titre], ['Adresse', panneau.getByText(adresse, { exact: true })]] as const) {
      await expect(texte).toBeVisible();
      const mesure = await texte.evaluate(element => {
        const contenu = document.createRange();
        contenu.selectNodeContents(element);
        const lignes = Array.from(contenu.getClientRects());
        let gauche = 0;
        let droite = document.documentElement.clientWidth;
        for (let cadre: Element | null = element; cadre; cadre = cadre.parentElement) {
          if (getComputedStyle(cadre).overflowX === 'visible') continue;
          const interieur = cadre.getBoundingClientRect().left + cadre.clientLeft;
          gauche = Math.max(gauche, interieur);
          droite = Math.min(droite, interieur + cadre.clientWidth);
        }
        return { lignes: lignes.length, coupe: Math.max(0, ...lignes.flatMap(rect => [gauche - rect.left, rect.right - droite])) };
      });
      expect(mesure.lignes, libelle).toBeGreaterThan(0);
      expect.soft(mesure.coupe, `${libelle} coupé en pixels`).toBeLessThanOrEqual(1);
    }
    await panneau.getByRole('button', { name: 'Revenir à la liste des messages' }).click();
    await expect(titre).toHaveCount(0);
    await expect(ligne).toBeVisible();
  });
}
