import { expect, test } from '@playwright/test';
import { ouvrirLApplication, ouvrirLaSurface } from './helpers/surfaces';

const comptes = [
  { id: 'outlook-pro', email: 'contact@example.test', provider: 'microsoft' },
  { id: 'outlook-perso', email: 'commercial@example.test', provider: 'microsoft' },
];

for (const [profil, reception, envoi] of [
  ['Outlook pro', comptes[0], comptes[1]],
  ['Outlook.com perso', comptes[1], comptes[0]],
] as const) {
  test(`j-microsoft-010 · ${profil} répond depuis un autre compte`, async ({ page, request }, info) => {
    const sujet = 'Devis pour une pompe';
    const adresse = 'client@example.test';
    const date = '2026-11-30T18:00:00Z';
    const envois: Array<{ compte: string | null; message: unknown }> = [];

    await page.route('**/api/email/auth/status', route => route.fulfill({ json: {
      connected: true, accounts: [reception, envoi],
    } }));
    await page.route('**/api/email/labels?**', route => route.fulfill({ json: [] }));
    await page.route('**/api/email/messages?**', route => {
      const requete = route.request();
      const compte = new URL(requete.url()).searchParams.get('account_id');
      if (requete.method() === 'POST') {
        envois.push({ compte, message: requete.postDataJSON() });
        return route.fulfill({ json: { id: 'reponse-fictive', labelIds: ['SENT'] } });
      }
      return route.fulfill({ json: { messages: compte === reception.id ? [{
        id: 'devis-fictif', subject: sujet, from: `Client <${adresse}>`, date, is_read: true,
      }] : [] } });
    });
    await page.route('**/api/email/messages/devis-fictif?**', route => route.fulfill({ json: {
      id: 'devis-fictif', subject: sujet, from_email: adresse, date,
      body_plain: 'Pouvez-vous me faire un devis ?', reply_to_emails: ['devis@example.test'],
      to_emails: [reception.email], cc_emails: [], is_read: true,
    } }));
    await page.route('**/api/email/messages/devis-fictif/classify?**', route => route.fulfill({ json: {
      priority: 'medium', score: 60,
    } }));

    await ouvrirLApplication(page, request);
    await ouvrirLaSurface(page, 'email.open');
    const panneau = page.getByTestId('email-panel');
    await panneau.getByRole('button').filter({ hasText: sujet }).click();
    await panneau.getByRole('button', { name: 'Répondre', exact: true }).click();
    // 0.90, Q1 des personas : toute composition vit dans l'onglet Rédaction du
    // volet Mail, le même formulaire qu'en 0.89 (compte d'envoi, modèles, Envoyer).
    const redaction = page.getByRole('tabpanel', { name: 'Rédaction' });
    await expect(redaction.getByRole('textbox', { name: 'Corps du message' })).toHaveValue(/Pouvez-vous me faire un devis \?/);
    await redaction.screenshot({ path: info.outputPath('composeur-ouvert.png'), animations: 'disabled' });

    const compte = redaction.getByRole('combobox', { name: 'Compte d’envoi' });
    await expect(compte).toHaveValue(reception.id);
    await compte.selectOption(envoi.id);
    await redaction.getByRole('combobox', { name: 'Modèle de réponse' }).selectOption('devis');
    await redaction.getByRole('button', { name: 'Insérer le modèle' }).click();
    const corps = redaction.getByRole('textbox', { name: 'Corps du message' });
    await expect(corps).toHaveValue(/Pour préparer votre devis.*> Pouvez-vous me faire un devis \?/s);
    const texteFinal = (await corps.inputValue()).replace('les quantités', 'le nombre de pompes');
    await corps.fill(texteFinal);
    await redaction.screenshot({ path: info.outputPath('reponse-preparee.png'), animations: 'disabled' });

    const boutonEnvoyer = redaction.getByRole('button', { name: 'Envoyer', exact: true });
    await boutonEnvoyer.click();
    const confirmation = page.getByRole('dialog', { name: 'Confirmer l’envoi de l’email' });
    await expect(confirmation.getByText(envoi.email, { exact: true })).toBeVisible();
    await expect(confirmation.getByText(/le nombre de pompes/)).toBeVisible();
    await expect(confirmation.getByText('devis@example.test', { exact: true }).first()).toBeVisible();
    await confirmation.screenshot({ path: info.outputPath('confirmation.png'), animations: 'disabled' });
    expect(envois).toEqual([]);
    await confirmation.getByRole('button', { name: 'Annuler', exact: true }).click();
    expect(envois).toEqual([]);
    await expect(compte).toHaveValue(envoi.id);
    await boutonEnvoyer.click();
    await confirmation.getByRole('button', { name: 'Confirmer et envoyer' }).click();
    await expect(confirmation).toBeHidden();
    expect(envois).toEqual([{ compte: envoi.id, message: expect.objectContaining({
      to: ['devis@example.test'], subject: `Re: ${sujet}`, body: texteFinal,
    }) }]);
  });
}
