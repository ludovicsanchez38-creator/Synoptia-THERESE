import { expect, test } from '@playwright/test';

import { ouvrirLApplication, ouvrirLaSurface } from './helpers/surfaces';

test('la liste garde le titre et la corbeille accessibles avec de longues étiquettes', async ({ page, request }, testInfo) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await ouvrirLApplication(page, request);
  await ouvrirLaSurface(page, 'tasks.open');

  const panneau = page.getByTestId('tasks-panel');
  const titre = `Relire la traduction avant envoi (${testInfo.project.name} ${testInfo.retry})`;
  const etiquettes = [
    'relecture de la brochure',
    'vérification du glossaire',
    'corrections typographiques',
    'validation du format de livraison',
    'comparaison des versions de la notice',
    'retour de la dernière épreuve au donneur d’ordre',
    'synchronisationTerminologiquePortugaiseEtFrançaiseDeLaNotice',
  ];
  await panneau.getByRole('button', { name: 'Liste', exact: true }).click();
  await panneau.getByRole('button', { name: 'Nouvelle tâche', exact: true }).click();
  await panneau.getByPlaceholder('Titre de la tâche').fill(titre);
  await panneau.getByLabel('Date limite', { exact: true }).fill('2027-01-21');
  await panneau.getByLabel('Tags', { exact: true }).fill(etiquettes.join(', '));
  await panneau.getByRole('button', { name: 'Enregistrer', exact: true }).click();

  const nomOuverture = `Ouvrir la tâche ${titre}`;
  const rangee = panneau.getByTestId('task-item').filter({
    has: page.getByRole('button', { name: nomOuverture, exact: true }),
  });
  const ouvrir = rangee.getByRole('button', { name: nomOuverture, exact: true });
  const corbeille = rangee.getByRole('button', { name: `Supprimer la tâche ${titre}`, exact: true });
  await expect(rangee).toBeVisible();
  await rangee.scrollIntoViewIfNeeded();
  const depassement = await rangee.evaluate((element) => element.scrollWidth - element.clientWidth);
  expect(depassement, 'débordement horizontal de la rangée').toBeLessThanOrEqual(1);
  const titreCliquable = await ouvrir.evaluate((element) => {
    const boite = element.getBoundingClientRect();
    return element.contains(document.elementFromPoint(boite.x + boite.width / 2, boite.y + boite.height / 2));
  });
  expect(titreCliquable, 'le titre doit rester accessible à la souris').toBe(true);
  await expect(ouvrir).toBeInViewport({ ratio: 1 });
  await expect(corbeille).toBeInViewport({ ratio: 1 });
  for (const etiquette of etiquettes) {
    await expect(rangee.getByText(etiquette, { exact: true })).toBeInViewport({ ratio: 1 });
  }
  await corbeille.click();
  await expect(rangee.getByText(`Supprimer « ${titre} » ?`)).toBeVisible();
  await rangee.getByRole('button', { name: 'Conserver la tâche' }).click();
  await ouvrir.click();
  await expect(panneau.getByLabel('Date limite', { exact: true })).toHaveValue('2027-01-21');
});
