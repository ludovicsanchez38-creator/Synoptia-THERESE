import { expect, test, type Page } from '@playwright/test';
import { authentifierAmorcageNavigateur, BACKEND_URL } from './helpers/backend';
import { ouvrirLaSurface, ouvrirLeCatalogue, passerLaMiseEnRoute } from './helpers/surfaces';
import { installReadOnlyShell, json } from './helpers/garde-lecture-seule';

async function chooseCapability(page: Page, name: string) {
  // 01/09/2026 : le bouton « Capacités » du composeur a été RETIRÉ en 0.48 —
  // « le tiroir s'ouvre par sa porte unique du rail (Plus d'outils) », dit le
  // commentaire de la coque. Les treize tests de ce fichier cherchaient donc
  // un bouton disparu depuis plusieurs versions, et attendaient trente
  // secondes avant de renoncer.
  // 0.90 : « Plus d'outils » n'est plus dans un rail ; la même fenêtre
  // s'ouvre par Outils, puis « Tout le catalogue » (helpers/surfaces).
  await ouvrirLeCatalogue(page);
  // Lot 3 DA : le centre s'intitule « Capacités » (maquette tiroir).
  const dialog = page.getByRole('dialog', { name: 'Capacités' });
  await expect(dialog).toBeVisible();
  await dialog.getByPlaceholder(/Chercher une capacité/).fill(name);
  // La liste se filtre après la saisie : attendre que la carte cherchée soit
  // là AVANT de cliquer, plutôt que de laisser le clic patienter trente
  // secondes sur une liste encore en train de se réduire.
  const carte = dialog.getByRole('button', { name: new RegExp(`^${name}`) }).first();
  await expect(carte).toBeVisible({ timeout: 10000 });
  await carte.click();
  // Le bandeau « Capacité : X » n'apparaît PLUS pour toutes les capacités.
  // Depuis la 0.49, une capacité dont la destination est de navigation ouvre
  // directement sa destination et remet la sélection à null : « le premier
  // geste suffit là où il en fallait deux ». Seules les cartes de type
  // `prompt` gardent leur étape de relecture, et donc leur bandeau. Attendre
  // le bandeau ici, c'est attendre le comportement d'avant — chaque test
  // vérifie ensuite ce qui le concerne : la vue ouverte, ou le composeur.
  //
  // 02/09/2026 : le `waitForTimeout(300)` qui suivait a ete retire. On attend
  // un ETAT — que le centre des capacites se soit refermé — jamais un delai.
  await expect(dialog).toBeHidden({ timeout: 10000 });
}

// 01/09/2026 : dix clics « Ouvrir X » ont été retirés de ces tests. Depuis la
// 0.49, choisir une capacité de navigation ouvre DIRECTEMENT sa destination —
// « la destination est DÉCLARÉE dans la carte : l'ouvrir au clic, plutôt que
// d'attendre une validation du composeur que rien n'annonce ». Le bouton
// intermédiaire n'existe plus, et les tests l'attendaient trente secondes.
test.describe('Prototype conversationnel - parcours unifiés des capacités', () => {
  test.beforeEach(async ({ page, request }) => {
    await passerLaMiseEnRoute(request);
    await installReadOnlyShell(page, BACKEND_URL);
    await authentifierAmorcageNavigateur(page);
    await page.goto('/?prototype=conversation-canvas&scenario=today');
    await expect(page.getByTestId('conversation-canvas-prototype')).toBeVisible();
  });

  test('Devis et factures : le bouton PDF du brouillon indique les mentions manquantes', async ({ page }) => {
    await page.route((url) => url.pathname === '/api/invoices', (route) => json(route, [{
      id: 'brouillon-c6', invoice_number: 'DEV-2026-001', contact_id: 'contact-1',
      contact_name: 'Camille Exemple', document_type: 'devis', currency: 'EUR',
      status: 'draft', client_address: '', issue_date: '2026-11-25',
      due_date: '2026-12-25', subtotal_ht: 100, total_tax: 20, total_ttc: 120, lines: [],
    }]));
    await page.route(`${BACKEND_URL}/api/invoices/billing/profile-status`, (route) => json(route, {
      is_complete: false, missing: ['SIRET'], pdf_missing: ['SIRET'],
    }));

    await ouvrirLaSurface(page, 'invoices.open');
    const brouillon = page.getByTestId('invoice-item').filter({ hasText: 'DEV-2026-001' });
    const pdf = brouillon.getByTitle('Générer et ouvrir le PDF');
    await expect(pdf).toBeEnabled();
    await expect(pdf).toHaveAccessibleDescription(/Paramètres > Profil.*SIRET.*adresse du destinataire/);
  });

  // DA lot 1 (10/09/2026) : l'établi « Par où commencer » vit désormais DANS
  // le composeur. Ce que B-320 protège n'a pas changé : le dernier contenu du
  // fil doit finir au-dessus du composeur une fois le fil défilé au bout. On
  // mesure le dernier enfant de la colonne intérieure, pas la boîte du
  // scroller (qui est la colonne entière, sous le composeur posé en absolu),
  // contre le bord haut de la carte du composeur.
  test('B-320 : le dernier contenu du fil reste entièrement visible au-dessus du composeur', async ({ page }, testInfo) => {
    for (const viewport of [
      { width: 1181, height: 820 },
      { width: 1063, height: 739 },
    ]) {
      await page.setViewportSize(viewport);

      const fil = page.getByTestId('prototype-conversation-scroll');
      // Le dernier enfant DOM de la colonne est, à l'accueil, le wrapper
      // vide des sources (hauteur 0) : on prend le dernier enfant VISIBLE.
      const dernierContenu = fil.locator('> div > :visible').last();
      const carteDuComposeur = page.getByTestId('composeur-carte');
      await expect(page.getByTestId('etabli-composeur')).toBeVisible();
      await fil.evaluate((element) => {
        element.scrollTop = element.scrollHeight;
      });

      // La base des parcours est presque vide : le fil tient souvent au-dessus
      // du composeur sans aucune réserve, et la seule mesure du dernier
      // contenu serait verte par construction (sabotage du 10/09/2026 :
      // `paddingBottom: 0` passait). Depuis B-1713, la réserve est extérieure
      // au viewport du fil : la marge couvre le fond du composeur et le
      // viewport s'arrête avant ce fond, sans ajouter de blanc au contenu.
      const reserveExterieure = await fil.evaluate((element) => parseFloat(getComputedStyle(element).marginBottom));
      const fondBox = await page.getByTestId('prototype-composer-backdrop').boundingBox();
      expect(fondBox).not.toBeNull();
      expect(reserveExterieure).toBeGreaterThanOrEqual(fondBox!.height);

      const [contenuBox, carteBox, filBox] = await Promise.all([
        dernierContenu.boundingBox(),
        carteDuComposeur.boundingBox(),
        fil.boundingBox(),
      ]);
      expect(contenuBox).not.toBeNull();
      expect(carteBox).not.toBeNull();
      expect(filBox).not.toBeNull();
      expect(filBox!.y + filBox!.height).toBeLessThanOrEqual(fondBox!.y);
      expect(contenuBox!.y + contenuBox!.height).toBeLessThanOrEqual(carteBox!.y);

      await page.screenshot({
        path: testInfo.outputPath(`b-320-${viewport.width}x${viewport.height}.png`),
      });
    }
  });

  test('B-947 : l’indice de défilement ne redimensionne pas le fond du composeur', async ({ page }) => {
    await page.setViewportSize({ width: 1063, height: 739 });
    await page.evaluate(() => document.fonts.ready);
    const fil = page.getByTestId('prototype-conversation-scroll');
    const fond = page.getByTestId('prototype-composer-backdrop');
    const indice = page.getByRole('button', { name: 'Voir la suite' });
    await fil.evaluate(element => { element.scrollTop = 0; });
    await expect(indice).toBeVisible();
    const hauteurAvecIndice = await fond.evaluate(element => element.getBoundingClientRect().height);

    // Vrai clic : la disparition de l'indice ne doit pas changer la hauteur
    // observée, sinon réserve -> taille du viewport -> indice forme une boucle.
    await indice.click();
    await expect(indice).toBeHidden();
    const hauteurSansIndice = await fond.evaluate(element => element.getBoundingClientRect().height);
    expect(hauteurSansIndice).toBe(hauteurAvecIndice);
    await expect.poll(() => fil.evaluate(element =>
      element.scrollHeight - element.scrollTop - element.clientHeight,
    )).toBeLessThanOrEqual(24);

    // Mesures atomiques pendant plusieurs images : une simple attente du
    // premier instant vert masquerait l'alternance 269/283 <-> 307/245.
    const mesures = await page.evaluate(async () => {
      const scroll = document.querySelector<HTMLElement>('[data-testid="prototype-conversation-scroll"]')!;
      const backdrop = document.querySelector<HTMLElement>('[data-testid="prototype-composer-backdrop"]')!;
      const carte = document.querySelector<HTMLElement>('[data-testid="composeur-carte"]')!;
      const resultat = [];
      for (let image = 0; image < 12; image++) {
        await new Promise(requestAnimationFrame);
        const enfants = [...scroll.firstElementChild!.children].filter(element => element.getBoundingClientRect().height > 0);
        resultat.push({
          hauteur: backdrop.getBoundingClientRect().height,
          reserveExterieure: parseFloat(getComputedStyle(scroll).marginBottom),
          basDuViewport: scroll.getBoundingClientRect().bottom,
          hautDuFond: backdrop.getBoundingClientRect().top,
          basDuContenu: enfants.at(-1)!.getBoundingClientRect().bottom,
          hautDeLaCarte: carte.getBoundingClientRect().top,
        });
      }
      return resultat;
    });
    for (const mesure of mesures) {
      expect(mesure.hauteur).toBe(hauteurAvecIndice);
      expect(mesure.reserveExterieure).toBeGreaterThanOrEqual(mesure.hauteur);
      expect(mesure.basDuViewport).toBeLessThanOrEqual(mesure.hautDuFond);
      expect(mesure.basDuContenu).toBeLessThanOrEqual(mesure.hautDeLaCarte);
    }
  });

  test('Tâches ouvre la vraie vue dans la coquille unifiée', async ({ page }) => {
    await chooseCapability(page, 'Tâches');

    await expect(page.getByTestId('prototype-unified-view')).toHaveAttribute('data-view', 'tasks');
    await expect(page.getByText('Relire le diagnostic', { exact: true })).toBeVisible();
    const url = new URL(page.url());
    expect(url.searchParams.get('prototype')).toBe('conversation-canvas');
    expect(url.searchParams.has('interface')).toBe(false);
  });

  test('Services d’IA ouvre directement les réglages IA', async ({ page }) => {
    // Le titre a change deux fois : « Modeles et providers » d'abord, puis
    // « Services d'IA ». « Modeles et variables » est une AUTRE capacite (les
    // gabarits de documents) : la renommer ici aurait fait passer le test
    // pour la mauvaise raison.
    await chooseCapability(page, 'Services d’IA');

    await expect(page.getByTestId('settings-tab-ai')).toBeVisible();
    const url = new URL(page.url());
    expect(url.searchParams.get('prototype')).toBe('conversation-canvas');
    expect(url.searchParams.has('interface')).toBe(false);
    expect(url.searchParams.has('action')).toBe(false);
    expect(url.searchParams.has('settings_tab')).toBe(false);
  });

  test('Personnalisation ouvre les réglages avancés réels', async ({ page }) => {
    await chooseCapability(page, 'Personnalisation');

    await expect(page.getByTestId('settings-modal')).toHaveAttribute('data-requested-tab', 'advanced');
    await expect(page.getByTestId('settings-modal')).toHaveAttribute('data-active-tab', 'advanced');
    await expect(page.getByTestId('settings-tab-advanced')).toBeVisible();
    await expect(page.getByTestId('settings-tab-advanced')).toHaveClass(/text-accent\b/);
    await expect(page.getByText('Comportement au lancement', { exact: true })).toBeVisible();
    await expect(page.getByTestId('ux-mode-toggle')).toBeVisible();
    const url = new URL(page.url());
    expect(url.searchParams.get('prototype')).toBe('conversation-canvas');
    expect(url.searchParams.has('interface')).toBe(false);
    expect(url.searchParams.has('action')).toBe(false);
    expect(url.searchParams.has('settings_tab')).toBe(false);
  });

  test('Références juridiques transmet la demande sans l’exposer dans l’URL', async ({ page }) => {
    await chooseCapability(page, 'Références juridiques');
    const composer = page.getByPlaceholder(/Demande à Thérèse/);
    await composer.fill('Analyse cette clause confidentielle avec le corpus vérifié.');
    await page.getByRole('button', { name: 'Poursuivre dans le chat' }).click();

    await expect(page.getByTestId('prototype-chat-surface')).toBeVisible();
    await expect(page.getByTestId('chat-message-input')).toHaveValue('Analyse cette clause confidentielle avec le corpus vérifié.');
    const url = new URL(page.url());
    expect(url.searchParams.has('prompt')).toBe(false);
    expect(url.searchParams.has('handoff')).toBe(false);
    expect(page.url()).not.toContain('confidentielle');
  });

  test('une demande libre poursuit la vraie conversation sans classement approximatif', async ({ page }) => {
    const composer = page.getByPlaceholder(/Demande à Thérèse/);
    await composer.fill('Compare précisément ces deux options confidentielles.');
    await page.getByRole('button', { name: 'Poursuivre dans le chat' }).click();

    await expect(page.getByTestId('prototype-chat-surface')).toBeVisible();
    await expect(page.getByTestId('chat-message-input')).toHaveValue('Compare précisément ces deux options confidentielles.');
    expect(page.url()).not.toContain('confidentielles');
  });

  test('le tiroir affiche et ouvre uniquement les conversations réellement enregistrées', async ({ page }) => {
    await page.getByRole('button', { name: 'Conversations' }).click();
    const drawer = page.getByTestId('prototype-conversation-drawer');

    await expect(drawer.getByText('Conversation réellement enregistrée')).toBeVisible();
    await expect(drawer.getByText('2 messages')).toBeVisible();
    await expect(drawer.getByText(/PROPULSER|Programme parrainage|12 conversations/)).toHaveCount(0);

    await drawer.getByText('Conversation réellement enregistrée').click();
    await expect(page.getByTestId('prototype-chat-surface')).toBeVisible();
    await expect(page.getByText('Réponse enregistrée')).toBeVisible();
    expect(new URL(page.url()).searchParams.has('interface')).toBe(false);
  });

  test('Word, PowerPoint et Excel ouvre la production guidée réelle', async ({ page }) => {
    await chooseCapability(page, 'Word, PowerPoint et Excel');
    // `capability-destination-message` et le bouton « Ouvrir le parcours
    // reel » ont ete retires avec l'etape intermediaire : une capacite de
    // type `prompt` pre-remplit directement le composeur. Ce qui compte
    // reste verifie plus bas — la surface ouverte et le texte propose.

    await expect(page.getByTestId('prototype-chat-surface')).toBeVisible();
    await expect(page.getByTestId('chat-message-input')).toHaveValue('Aide-moi à produire un document (DOCX, PPTX ou XLSX) :');
  });

  test('Calculateurs appelle le vrai moteur local et affiche son résultat', async ({ page }, testInfo) => {
    await chooseCapability(page, 'Calculateurs');
    const canvas = page.getByTestId('calculator-workspace-canvas');
    await expect(canvas).toBeVisible();
    await canvas.getByLabel('Investissement').fill('10000');
    await canvas.getByLabel('Gain total').fill('12000');
    await canvas.getByRole('button', { name: 'Calculer avec le moteur local' }).click();
    await expect(canvas.getByTestId('calculator-result')).toContainText('20 %');
    await canvas.getByLabel('Gain total').fill('15000');
    await canvas.getByRole('button', { name: 'Calculer avec le moteur local' }).click();
    await expect(canvas.getByTestId('calculator-result')).toContainText('50 %');
    await page.screenshot({ path: testInfo.outputPath('calculateurs-roi.png'), fullPage: true });
  });

  test('Images ouvre le studio réel et exige une confirmation avant génération', async ({ page }) => {
    const generations: string[] = [];
    const ecritures: string[] = [];
    page.on('request', (request) => {
      const { pathname } = new URL(request.url());
      if (!['GET', 'OPTIONS'].includes(request.method()) && request.url().startsWith(BACKEND_URL)) {
        ecritures.push(`${request.method()} ${pathname}`);
      }
      if (request.method() === 'POST' && pathname === '/api/images/generate') {
        generations.push(request.postData() || '');
      }
    });
    // 30/10/2026 (correctifs 0.83). Depuis le lot confidentialité, un premier
    // usage cloud ENREGISTRE l'accord dans le moteur avant l'envoi : le moteur
    // refuse la génération sans lui (`exiger_accord('images', …)`), et le
    // client vide la file des accords avant toute écriture métier
    // (`apiFetch`). Le repli de ce fichier refusait ce POST en 405 : la file
    // ne se vidait pas, la génération ne partait jamais et le studio affichait
    // « Impossible de contacter le serveur ». Seul ce test admet cette écriture,
    // et il vérifie ce que l'application envoie et dans quel ordre.
    const accords: Record<string, unknown>[] = [];
    // Bouchon propre à ce scénario : aucune génération ne rejoint un service.
    await page.route(`${BACKEND_URL}/api/images/generate`, async (route) => {
      if (route.request().method() !== 'POST') return route.fallback();
      return json(route, {
        id: 'image-generated', provider: 'gpt-image-2', file_name: 'visuel.png', file_size: 1200,
        mime_type: 'image/png', created_at: '2026-07-14T10:00:00Z', prompt: 'Portrait éditorial de Thérèse',
        download_url: '/api/images/download/image-generated',
      });
    });
    await page.route(`${BACKEND_URL}/api/consents`, async (route) => {
      if (route.request().method() !== 'POST') return route.fallback();
      const decision = route.request().postDataJSON() as Record<string, unknown>;
      accords.push(decision);
      return json(route, {
        grants: [{
          purpose: decision.purpose, provider: decision.provider, timestamp: decision.occurred_at,
          dataCategories: decision.data_categories, textVersion: decision.text_version,
        }],
        history: [],
      });
    });

    await chooseCapability(page, 'Images');
    const canvas = page.getByTestId('images-workspace-canvas');
    await expect(canvas).toBeVisible();
    await canvas.getByLabel('Description du visuel').fill('Portrait éditorial de Thérèse');
    await canvas.getByRole('button', { name: 'Préparer la génération' }).click();
    await expect(canvas.getByText(/tu consens à transmettre ces données à GPT Image 2/)).toBeVisible();
    expect(generations).toEqual([]);
    expect(accords).toEqual([]);

    await canvas.getByRole('button', { name: 'Confirmer et générer' }).click();
    await expect(canvas.getByTestId('selected-generated-image')).toContainText('Portrait éditorial de Thérèse');
    expect(generations).toHaveLength(1);
    // L'accord part une fois, AVANT la génération, avec ce que le moteur
    // valide (`Decision`, routers/consents.py) et le profil du moteur.
    expect(accords).toEqual([{
      event_id: expect.stringMatching(/^[a-zA-Z0-9-]+$/),
      purpose: 'images',
      provider: 'gpt-image-2',
      granted: true,
      text_version: '3',
      data_categories: ['description du visuel', 'format', 'qualité'],
      occurred_at: expect.stringMatching(/^\d{4}-\d{2}-\d{2}T.*Z$/),
      data_profile: await page.evaluate(() => localStorage.getItem('therese:data-profile')),
    }]);
    expect(ecritures).toEqual(['POST /api/consents', 'POST /api/images/generate']);
    expect(new URL(page.url()).searchParams.has('interface')).toBe(false);
  });

  test('Relances et alertes ouvre les échéances réellement enregistrées', async ({ page }) => {
    await chooseCapability(page, 'Relances et alertes');

    const canvas = page.getByTestId('follow-ups-workspace-canvas');
    await expect(canvas).toBeVisible();
    await expect(canvas.getByText('Proposition accompagnement', { exact: true })).toBeVisible();
    await expect(canvas.getByText('Camille Martin', { exact: true })).toBeVisible();
    await expect(canvas.getByText('Valider la prochaine étape', { exact: true })).toBeVisible();
  });

  test('Voix ouvre la transcription de fichier et la synthèse locale', async ({ page }) => {
    await chooseCapability(page, 'Voix et transcription');

    const canvas = page.getByTestId('voice-workspace-canvas');
    await expect(canvas).toBeVisible();
    await expect(canvas.getByText('Whisper local')).toBeVisible();
    await expect(canvas.getByRole('button', { name: 'Générer l’audio local' })).toBeDisabled();
    await canvas.getByLabel('Texte à lire').fill('Bonjour Ludo.');
    await expect(canvas.getByRole('button', { name: 'Générer l’audio local' })).toBeEnabled();
  });

  test('Actions et relances ouvre le panneau d’exécution existant dans la coque', async ({ page }) => {
    await chooseCapability(page, 'Actions et relances');

    const actionPanel = page.getByRole('heading', { name: 'Actions' });
    await expect(actionPanel).toBeVisible();
    await expect(page.getByText('Rapport hebdomadaire', { exact: true })).toBeVisible();
    await expect(page.getByText('Prépare une synthèse vérifiable de la semaine.', { exact: true })).toBeVisible();
  });

  test('Livrables agrège le suivi réel en lecture seule', async ({ page }, testInfo) => {
    const mutations: string[] = [];
    page.on('request', (request) => {
      if (request.url().startsWith(`${BACKEND_URL}/`) && request.method() !== 'GET') {
        mutations.push(`${request.method()} ${new URL(request.url()).pathname}`);
      }
    });
    await chooseCapability(page, 'Livrables et suivi client');

    const canvas = page.getByTestId('deliverables-workspace-canvas');
    await expect(canvas).toBeVisible();
    await expect(canvas.getByRole('heading', { name: 'Accompagnement Camille' })).toBeVisible();
    await expect(canvas.getByText('Diagnostic IA', { exact: true })).toBeVisible();
    await expect(canvas.getByText('Plan d’action', { exact: true })).toBeVisible();
    await expect(canvas.getByText('Relire le diagnostic', { exact: true })).toBeVisible();
    await expect(canvas.getByText('Facture F-2026-001', { exact: true })).toBeVisible();
    await expect(canvas).toContainText('La facturation est reliée au contact du projet');
    expect(mutations).toEqual([]);
    await page.screenshot({ path: testInfo.outputPath('livrables-suivi-client.png'), fullPage: true });
  });
});
