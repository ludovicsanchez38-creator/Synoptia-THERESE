/**
 * DA « Application affinée », lot 9 : la coque de l'écran Paramètres.
 *
 * Gardes mécaniques du design `docs/plans/2026-09-11-da-lot9-parametres-design.md`
 * (version 6) : la césure du corps, la nav en grille sous 1024 px, les neuf
 * rubriques et leurs libellés, le titre de niveau 1, le chargement en
 * squelettes, un Réessayer par action et le focus qui survit à la reprise, le
 * lexique des noms accessibles, et la règle « une erreur ne s'annonce qu'une
 * fois ».
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { open } from '@tauri-apps/plugin-dialog';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { SettingsModal } from './SettingsModal';
import type { LLMEffort } from '../../services/api/config';
import { usePersonalisationStore } from '../../stores/personalisationStore';

vi.mock('../../services/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../services/api')>()),
  getApiKeysWithCorrupted: vi.fn().mockResolvedValue({ keys: {}, corrupted: [], sources: {} }),
  getLLMConfig: vi.fn().mockResolvedValue({
    provider: 'anthropic',
    model: 'claude-sonnet-4-6',
    available_models: [],
    effort: 'auto',
  }),
  setLLMConfig: vi.fn().mockResolvedValue({}),
  getPreferences: vi.fn().mockResolvedValue({}),
  getEscalationStatus: vi.fn(),
  getStats: vi.fn().mockResolvedValue(null),
  getProfile: vi.fn().mockResolvedValue(null),
  setWorkingDirectory: vi.fn(),
  getWorkingDirectory: vi.fn().mockResolvedValue({ path: null, exists: false }),
  getOllamaStatus: vi.fn().mockResolvedValue(null),
  getSystemResources: vi.fn().mockResolvedValue(null),
  hasGroqKey: vi.fn().mockResolvedValue(false),
  getWebSearchStatus: vi.fn().mockResolvedValue({
    enabled: true,
    providers: { gemini: 'indisponible', others: 'indisponible' },
    description: '',
  }),
}));

function source(fichier: string): string {
  return readFileSync(join(process.cwd(), 'src/components/settings', fichier), 'utf8');
}

async function ouvrir(onglet?: string) {
  const rendu = render(<SettingsModal isOpen onClose={vi.fn()} />);
  await waitFor(() => expect(screen.getByTestId('settings-modal')).toBeInTheDocument());
  if (onglet) fireEvent.click(screen.getByTestId(`settings-tab-${onglet}`));
  return rendu;
}

/** Le panneau de la rubrique visible. */
function panneau(): HTMLElement {
  const modale = screen.getByTestId('settings-modal');
  const actif = modale.getAttribute('data-active-tab');
  const element = modale.querySelector(`#settings-panel-${actif}`);
  if (!(element instanceof HTMLElement)) throw new Error('panneau introuvable');
  return element;
}

beforeEach(async () => {
  vi.clearAllMocks();
  // `clearAllMocks` efface les APPELS, pas les implémentations : sans cette
  // remise à zéro, la promesse pendante du test de chargement resterait posée
  // pour tous les suivants.
  const api = await import('../../services/api');
  vi.mocked(api.getApiKeysWithCorrupted).mockResolvedValue({ keys: {}, corrupted: [], sources: {} });
  vi.mocked(api.setLLMConfig).mockResolvedValue(undefined as never);
  usePersonalisationStore.setState({ uxMode: 'contributeur' });
});

describe('lot 9, garde 1 : la coque bascule à 1024 px, plus à 640', () => {
  // Les quatre `className` du lot (corps :784, nav :786, son premier enfant
  // :788, les boutons role="tab" :830) n'ont plus AUCUNE variante `sm:`.
  // Laisser une seule de ces seize fait se croiser les bordures entre 640 et
  // 1023 px, la nav étant alors AU-DESSUS du panneau et non à sa gauche.
  const SM_DU_LOT = [
    'sm:flex-row',
    'sm:block',
    'sm:w-44',
    'sm:overflow-y-auto',
    'sm:border-b-0',
    'sm:border-r',
    'sm:py-2',
    'sm:mb-2',
    'sm:min-w-0',
    'sm:border-b',
    'sm:border-r-0',
    'sm:px-4',
    'sm:py-3',
    'sm:w-full',
    'sm:gap-3',
    'sm:border-r-2',
  ];

  // Les trois bordures de l'onglet, SANS préfixe : aucune des seize ne les
  // touche (revue v5, point 2). Chacune est unique au fichier.
  const BORDURES_DE_L_ONGLET = ['border-b-2', 'border-transparent', 'border-accent-cyan'];

  it('aucune des seize classes `sm:` du lot ne subsiste', () => {
    const src = source('SettingsModal.tsx');
    for (const classe of SM_DU_LOT) {
      expect(src, `classe ${classe} encore présente`).not.toContain(classe);
    }
  });

  it('l’onglet n’a plus de bordure du tout, c’est le fond teinté qui porte l’état', () => {
    const src = source('SettingsModal.tsx');
    for (const classe of BORDURES_DE_L_ONGLET) {
      expect(src, `bordure ${classe} encore présente`).not.toContain(classe);
    }
    expect(src).toContain('bg-accent-tint');
  });

  it('le cadre garde une hauteur stable et les espacements restent adaptés à la fenêtre', () => {
    const src = source('SettingsModal.tsx');
    expect(src).toContain('h-[calc(100dvh-1rem)]');
    expect(src).toContain('sm:h-[85dvh]');
    expect(src).toContain('sm:px-6');
    expect(src).toContain('sm:py-4');
    expect(src).toContain('sm:p-6');
  });

  it('la grille passe de deux à trois colonnes à 480 px, puis en barre latérale à 1024 px', () => {
    const src = source('SettingsModal.tsx');
    expect(src).toContain('min-[1024px]:flex-row');
    const classesNavigation = src.match(/<nav role="tablist"[^>]*className="([^"]+)"/)?.[1].split(' ');
    expect(classesNavigation).toEqual(expect.arrayContaining([
      'grid', 'grid-cols-2', 'min-[480px]:grid-cols-3', 'min-[1024px]:block',
      'min-[1024px]:w-60', 'max-h-[45%]', 'min-[1024px]:max-h-none', 'overflow-y-auto',
    ]));
    expect(src).toContain('className="col-span-full ');
  });

  it('les neuf rubriques gardent leurs ids et prennent les libellés de la maquette', async () => {
    await ouvrir();

    const attendus: [string, string][] = [
      ['profile', 'Profil'],
      ['ai', 'Service d’IA'],
      ['services', 'Services'],
      ['accessibility', 'Accessibilité et affichage'],
      ['tools', 'Connecteurs'],
      ['agents', 'Agents'],
      ['privacy', 'Sécurité et confidentialité'],
      ['advanced', 'Avancé'],
      ['about', 'À propos et mise à jour'],
    ];

    for (const [id, libelle] of attendus) {
      const onglet = screen.getByTestId(`settings-tab-${id}`);
      expect(onglet, `libellé de ${id}`).toHaveTextContent(libelle);
      expect(onglet).toHaveAttribute('role', 'tab');
    }

    expect(screen.getByTestId('settings-tab-profile')).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByTestId('settings-tab-ai')).toHaveAttribute('aria-selected', 'false');
    expect(screen.getByTestId('ux-mode-toggle')).toBeInTheDocument();
  });

  it('en mode standard, Connecteurs est visible et les rubriques masquées restent nommées (BUG-159)', async () => {
    usePersonalisationStore.setState({ uxMode: 'standard' });
    await ouvrir();

    expect(screen.getByTestId('settings-hidden-tabs')).toHaveTextContent(
      'Masquées ici : Agents, Avancé.',
    );
    // La modale entre en fondu (motion, opacité de 0 à 1) : toBeVisible lu
    // tout de suite échouait sous charge, avant la première image. On attend
    // la fin du fondu ; l'onglet doit toujours finir visible.
    const connecteurs = await screen.findByRole('tab', { name: 'Connecteurs' });
    await waitFor(() => expect(connecteurs).toBeVisible());
  });
});

describe('lot 9, garde 8 : le titre de la modale est un h1', () => {
  it('h1#settings-title « Paramètres », sans font-editorial', async () => {
    await ouvrir();

    const titre = screen.getByRole('heading', { level: 1, name: 'Paramètres' });
    expect(titre).toHaveAttribute('id', 'settings-title');
    expect(titre.className).not.toMatch(/font-editorial/);
    expect(screen.getByTestId('settings-modal')).toHaveAttribute(
      'aria-labelledby',
      'settings-title',
    );
    // Le filet reste : un nom accessible même si le titre disparaissait.
    expect(screen.getByTestId('settings-modal')).toHaveAttribute('aria-label', 'Paramètres');
  });
});

describe('lot 9, garde 2 : le chargement montre six squelettes, pas un spinner', () => {
  it('six barres en grille de deux colonnes et un role="status" qui dit la lecture', async () => {
    const api = await import('../../services/api');
    vi.mocked(api.getApiKeysWithCorrupted).mockReturnValueOnce(new Promise(() => {}));

    render(<SettingsModal isOpen onClose={vi.fn()} />);
    await waitFor(() => expect(screen.getByTestId('settings-modal')).toBeInTheDocument());

    const statut = screen.getByRole('status');
    expect(statut).toHaveTextContent('Lecture des réglages…');

    const grille = panneau().querySelector('.grid-cols-2');
    expect(grille, 'la grille des squelettes est absente').not.toBeNull();
    expect(grille?.className).toMatch(/gap-2\.5/);
    expect(grille?.querySelectorAll('[aria-hidden="true"]').length).toBe(6);
  });

  it('pendant le chargement, `operationStatus` est tu', () => {
    // Le jumeau de cette garde, pour `error`, est un test de RENDU : il vit
    // dans « garde 4 » (revue du diff, point 5). Celle-ci ne regarde que
    // `operationStatus`, et son nom le dit maintenant.
    const src = source('SettingsModal.tsx');
    expect(src).toMatch(/!loading && operationStatus|operationStatus && !loading/);
  });
});

describe('lot 9, garde 5 : un Réessayer par action, jamais un pour trois', () => {
  it('sans erreur ni lecture en échec, aucun Réessayer sur la rubrique IA', async () => {
    await ouvrir('ai');
    await waitFor(() => expect(document.getElementById('settings-api-key')).not.toBeNull());

    expect(screen.queryByRole('button', { name: /Réessayer/ })).toBeNull();
  });

  it('une lecture en échec donne « Réessayer le chargement », et lui seul', async () => {
    const api = await import('../../services/api');
    vi.mocked(api.getApiKeysWithCorrupted).mockRejectedValueOnce(new Error('lecture refusée'));

    await ouvrir();
    await waitFor(() => expect(screen.getByTestId('settings-load-warning')).toBeInTheDocument());

    expect(screen.getByRole('button', { name: 'Réessayer le chargement' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Réessayer' })).toBeNull();
  });

  it('les deux Réessayer coexistent quand les deux états sont vrais', async () => {
    const api = await import('../../services/api');
    vi.mocked(api.getApiKeysWithCorrupted).mockRejectedValueOnce(new Error('lecture refusée'));
    vi.mocked(api.setLLMConfig).mockRejectedValueOnce(new Error('Le service a refusé'));

    await ouvrir('ai');
    await waitFor(() => expect(document.getElementById('settings-api-key')).not.toBeNull());
    fireEvent.click(screen.getByRole('button', { name: /Mistral AI/ }));

    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Réessayer' })).toBeInTheDocument(),
    );
    // Deux actions distinctes, deux boutons, jamais fusionnés.
    expect(screen.getByRole('button', { name: 'Réessayer le chargement' })).toBeInTheDocument();
  });

  it('le seul « Enregistrer » à testid du profil reste au pied de la modale', async () => {
    await ouvrir();
    await waitFor(() => expect(screen.getAllByTestId('settings-save-btn')).toHaveLength(1));
    expect(screen.getByTestId('settings-save-btn')).toHaveTextContent('Enregistrer');
  });

  it('le bandeau de lecture partielle passe par Alerte, ton attention', async () => {
    const api = await import('../../services/api');
    vi.mocked(api.getApiKeysWithCorrupted).mockRejectedValueOnce(new Error('lecture refusée'));

    await ouvrir();
    const bandeau = await screen.findByTestId('settings-load-warning');

    expect(bandeau).toHaveAttribute('role', 'alert');
    expect(bandeau.className).toContain('bg-[var(--color-warning-tint)]');
    // La forme d'`Alerte`, pas celle du bandeau maison : le titre est un `b`,
    // le corps un `p` sous lui, le geste dans un conteneur `mt-2`.
    expect(bandeau.className).toMatch(/items-start/);
    expect(bandeau.className).toMatch(/gap-3/);
    expect(bandeau.className).toMatch(/px-4/);
    expect(bandeau.className).toMatch(/py-3/);
    expect(bandeau.className).toMatch(/rounded-sm/);
    expect(bandeau.querySelector('b')?.className).toMatch(/text-warning/);
    expect(bandeau).toHaveTextContent('Ce réglage n’a pas pu être lu : clés API.');
    expect(bandeau).toHaveTextContent(
      'Les valeurs affichées ici sont des valeurs par défaut, pas ta configuration réelle.',
    );
  });
});

describe('lot 9, garde 5 : pendant la relecture, le bouton reste mais ne repart pas', () => {
  // Écrite APRÈS le code, et verte du premier coup : la garde 5 du design la
  // prescrit, les autres cas de la garde étaient rouges, celui-ci ne l'a jamais
  // été. Il ferme la porte au lieu de la prouver ouverte, et on le dit.
  it('un second clic pendant `loading` n’appelle pas `loadSettings` une fois de plus', async () => {
    const api = await import('../../services/api');
    vi.mocked(api.getApiKeysWithCorrupted).mockRejectedValueOnce(new Error('lecture refusée'));

    await ouvrir();
    const bouton = await screen.findByRole('button', { name: 'Réessayer le chargement' });
    expect(vi.mocked(api.getApiKeysWithCorrupted)).toHaveBeenCalledTimes(1);

    // La relecture ne rend jamais la main : on reste dans l'état `loading`.
    vi.mocked(api.getApiKeysWithCorrupted).mockReturnValueOnce(new Promise(() => {}));
    fireEvent.click(bouton);
    await waitFor(() => expect(bouton).toHaveAttribute('aria-disabled', 'true'));

    // Le bandeau n'a pas été vidé : le bouton est toujours là, et il a le focus
    // s'il l'avait. C'est tout l'objet de la règle.
    expect(bouton).toBeInTheDocument();
    expect(bouton.hasAttribute('disabled')).toBe(false);

    fireEvent.click(bouton);
    fireEvent.click(bouton);
    expect(vi.mocked(api.getApiKeysWithCorrupted)).toHaveBeenCalledTimes(2);

    // Pendant la relecture, les autres reprises se taisent.
    expect(screen.queryByRole('button', { name: 'Réessayer' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Réessayer l’effort' })).toBeNull();
  });
});

describe('lot 9, garde 5 bis : le focus survit à la reprise du chargement', () => {
  it('« Réessayer le chargement » ne porte jamais `disabled`, seulement `aria-disabled`', () => {
    // Un `disabled` posé sur l'élément qui a le focus le renvoie au `body` :
    // c'est exactement le défaut qu'on répare.
    const src = source('SettingsModal.tsx');
    expect(src).toMatch(/aria-disabled=\{loading\}/);
    expect(src).toContain('aria-disabled:cursor-wait');
  });

  it('après une reprise réussie, le focus passe au tabpanel et non au body', async () => {
    const api = await import('../../services/api');
    vi.mocked(api.getApiKeysWithCorrupted).mockRejectedValueOnce(new Error('lecture refusée'));

    await ouvrir();
    const bouton = await screen.findByRole('button', { name: 'Réessayer le chargement' });
    bouton.focus();
    expect(document.activeElement).toBe(bouton);

    fireEvent.click(bouton);

    await waitFor(() => expect(screen.queryByTestId('settings-load-warning')).toBeNull());
    expect(document.activeElement).not.toBe(document.body);
    expect(document.activeElement).toBe(
      screen.getByTestId('settings-modal').querySelector('#settings-panel-profile'),
    );
  });

  it('`loadSettings` rend la liste des lectures en échec, après le finally', () => {
    const src = source('SettingsModal.tsx');
    expect(src).toMatch(/async function loadSettings\(\): Promise<string\[\]>/);
    // Le `return` est la DERNIÈRE instruction : un `return` avant le `try`
    // sauterait l'application des données et ouvrirait la modale vide.
    expect(src).toMatch(/finally \{\s*\n\s*setLoading\(false\);\s*\n\s*\}\s*\n\s*return restants;/);
  });
});

describe('lot 9, garde 4 : une erreur ne s’annonce qu’une fois', () => {
  it('un refus d’enregistrement du fournisseur ne donne qu’une alerte, celle de la coque', async () => {
    const api = await import('../../services/api');
    vi.mocked(api.setLLMConfig).mockRejectedValueOnce(new Error('Le service a refusé'));

    await ouvrir('ai');
    await waitFor(() => expect(document.getElementById('settings-api-key')).not.toBeNull());
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /Mistral AI/ })).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole('button', { name: /Mistral AI/ }));

    await waitFor(() => expect(screen.getAllByRole('alert').length).toBeGreaterThan(0));
    const alertes = screen.getAllByRole('alert');
    expect(alertes).toHaveLength(1);
    expect(alertes[0]).toHaveTextContent('Le service a refusé');
    // `cleInvalide` est faux : le champ de clé ne se déclare pas invalide.
    expect(document.getElementById('settings-api-key')).not.toHaveAttribute('aria-invalid');
  });

  // Revue du diff, point 1 : « une fois » ne veut pas dire « zéro fois ».
  // Quand la coque se tait sur `cleInvalide`, il faut que la carte du service
  // parle -- or elle ne rend son alerte que dans la branche `needsApiKey`.
  // Ollama joignable et VIDE est le seul état qui traverse les deux silences :
  // son catalogue est vide (`catalogueModeles.ts:316`, `models: []`) et
  // `ollamaModels` ne se remplit que si le service annonce au moins un modèle
  // (`SettingsModal.tsx:268`), donc `defaultModel` est vide et tout le bloc qui
  // remet l'erreur à zéro est sauté.
  it('un refus de clé suivi d’un passage sur Ollama sans modèle reste annoncé', async () => {
    const api = await import('../../services/api');
    vi.mocked(api.getOllamaStatus).mockResolvedValueOnce({
      available: true,
      base_url: 'http://127.0.0.1:11434',
      models: [],
      error: null,
    } as never);

    await ouvrir('ai');
    await waitFor(() => expect(document.getElementById('settings-api-key')).not.toBeNull());

    const champ = document.getElementById('settings-api-key') as HTMLInputElement;
    fireEvent.change(champ, { target: { value: 'mauvaise-clé' } });
    fireEvent.keyDown(champ, { key: 'Enter' });

    const REFUS = 'La clé API doit commencer par "sk-ant-"';
    await waitFor(() => expect(screen.getAllByRole('alert')).toHaveLength(1));
    expect(screen.getAllByRole('alert')[0]).toHaveTextContent(REFUS);

    const grille = screen.getByRole('group', { name: 'Choix du service d’IA' });
    const carteOllama = within(grille).getByRole('button', { name: /Ollama/ });
    expect(carteOllama).not.toBeDisabled();
    fireEvent.click(carteOllama);
    await waitFor(() => expect(carteOllama).toHaveAttribute('aria-pressed', 'true'));

    // L'erreur est toujours posée : elle doit être rendue QUELQUE PART.
    const alertes = screen.getAllByRole('alert');
    expect(alertes, 'le refus de clé n’est plus rendu nulle part').toHaveLength(1);
    expect(alertes[0]).toHaveTextContent(REFUS);
  });

  // Revue du diff, point 5 : la garde de source voisine promettait « error et
  // operationStatus sont tus » et ne vérifiait que le second. Celle-ci naît
  // VERTE -- le `loading ||` est déjà là (`SettingsModal.tsx:957`) -- et on le
  // dit : elle ferme la porte au lieu de la prouver ouverte. Vérifiée par
  // sabotage le 11/09 (retrait du `loading ||` : rouge, « Le service a refusé »
  // réapparaît sous les squelettes).
  it('pendant la relecture, l’erreur de la coque se tait pour de bon (rendu)', async () => {
    const api = await import('../../services/api');
    vi.mocked(api.getApiKeysWithCorrupted).mockRejectedValueOnce(new Error('lecture refusée'));
    vi.mocked(api.setLLMConfig).mockRejectedValueOnce(new Error('Le service a refusé'));

    await ouvrir('ai');
    await waitFor(() => expect(document.getElementById('settings-api-key')).not.toBeNull());
    fireEvent.click(
      within(screen.getByRole('group', { name: 'Choix du service d’IA' })).getByRole('button', {
        name: /Mistral AI/,
      }),
    );
    await waitFor(() =>
      expect(
        screen.getAllByRole('alert').some((a) => a.textContent?.includes('Le service a refusé')),
      ).toBe(true),
    );

    // La relecture ne rend jamais la main : on reste dans l'état `loading`.
    vi.mocked(api.getApiKeysWithCorrupted).mockReturnValueOnce(new Promise(() => {}) as never);
    const bouton = screen.getByRole('button', { name: 'Réessayer le chargement' });
    fireEvent.click(bouton);
    await waitFor(() => expect(bouton).toHaveAttribute('aria-disabled', 'true'));

    const alertes = screen.getAllByRole('alert');
    expect(
      alertes.map((a) => a.getAttribute('data-testid')),
      'une alerte autre que le bandeau de lecture partielle survit au chargement',
    ).toEqual(['settings-load-warning']);
  });
});

describe('lot 9, garde 7 : rien sous 14 px au contact d’un interactif', () => {
  it('aucun bouton `sm` dans les trois fichiers de la rubrique', () => {
    for (const fichier of ['SettingsModal.tsx', 'LLMTab.tsx', 'ProfileTab.tsx']) {
      expect(source(fichier), `${fichier} garde un bouton sm`).not.toContain('size="sm"');
    }
  });

  it('l’aide « Fonctions avancées » est hors du label de l’interrupteur', async () => {
    await ouvrir();

    const interrupteur = screen.getByTestId('ux-mode-toggle');
    const label = interrupteur.closest('label');
    expect(label, 'l’interrupteur n’est plus dans un label').not.toBeNull();
    expect(label).toHaveTextContent('Mode Contributeur');
    expect(label).not.toHaveTextContent('Fonctions avancées');
    expect(screen.getByText('Fonctions avancées').className).toMatch(/text-xs/);
  });

  it('aucun texte en 12 px dans le sous-arbre d’un interactif du panneau', async () => {
    await ouvrir('ai');
    // Attendre la FIN du chargement : sinon le panneau ne contient que
    // l'attente, et la garde serait verte sans avoir rien regardé.
    await waitFor(() => expect(document.getElementById('settings-api-key')).not.toBeNull());

    const fautifs: string[] = [];
    panneau()
      .querySelectorAll('button, a[href], input, select, textarea, [role="switch"]')
      .forEach((interactif) => {
        const cible = [interactif, ...Array.from(interactif.querySelectorAll('*'))];
        for (const noeud of cible) {
          if (noeud.className && String(noeud.className).includes('text-xs')) {
            fautifs.push(`${interactif.tagName.toLowerCase()} > ${noeud.tagName.toLowerCase()}`);
          }
        }
      });

    expect(fautifs, `12 px sous un interactif : ${fautifs.join(', ')}`).toEqual([]);
  });

  it('l’interrupteur du mode contributeur a un curseur centré dans sa piste', () => {
    // Piste 40 x 24 px, curseur 20 px, inset 2 px, course 16 px : 2 + 20 + 16
    // = 38 pour 40, symétrique aux 2 px de départ.
    const src = source('SettingsModal.tsx');
    expect(src).toMatch(/w-10 h-6/);
    expect(src).toMatch(/w-5 h-5/);
    expect(src).toContain('peer-checked:translate-x-4');
    expect(src).not.toMatch(/w-9 h-5/);
  });
});

describe('lot 9, garde 9 : les noms accessibles suivent le lexique', () => {
  // Recopie du tableau INTERDITS de `src/lib/lexique.test.ts:27-37` : ce
  // fichier-là ne lit que des registres exportés, il ne peut pas voir un nom
  // accessible rendu. Ici la garde est un test de RENDU.
  const INTERDITS: [string, RegExp][] = [
    ['sidecar', /\bsidecar\b/i],
    ['Qdrant', /\bqdrant\b/i],
    ['tools (anglais)', /\btools?\b/],
    ['BYOK', /\bBYOK\b/],
    ['LLM', /\bLLMs?\b/],
    ['MCP', /\bMCP\b/],
    ['provider', /\bproviders?\b/i],
  ];

  function nomsAccessibles(): string[] {
    const modale = screen.getByTestId('settings-modal');
    const noms: string[] = [];
    modale.querySelectorAll('[aria-label]').forEach((element) => {
      noms.push(element.getAttribute('aria-label') ?? '');
    });
    modale
      .querySelectorAll('button, [role="group"], [role="tablist"], [role="switch"], h1, h2, h3')
      .forEach((element) => {
        if (!element.hasAttribute('aria-label')) noms.push(element.textContent ?? '');
      });
    noms.push(modale.getAttribute('aria-label') ?? '');
    return noms.filter(Boolean);
  }

  function violations(): string[] {
    return nomsAccessibles().flatMap((nom) =>
      INTERDITS.filter(([, motif]) => motif.test(nom)).map(([terme]) => `${terme} dans « ${nom} »`),
    );
  }

  it('rubrique IA : aucun terme interdit, et le groupe s’appelle « Choix du service d’IA »', async () => {
    await ouvrir('ai');
    await waitFor(() => expect(document.getElementById('settings-api-key')).not.toBeNull());

    expect(
      screen.getByRole('group', { name: 'Choix du service d’IA' }),
    ).toBeInTheDocument();
    expect(violations()).toEqual([]);
  });

  it('rubrique Profil : aucun terme interdit', async () => {
    await ouvrir();
    expect(violations()).toEqual([]);
  });
});

describe('changement de modèle : effort proposé', () => {
  it('revient à Auto si le nouveau modèle ne propose pas Très élevé, et l’affiche', async () => {
    const api = await import('../../services/api');
    let model = 'gpt-6.1-sol';
    let effort = 'xhigh';
    vi.mocked(api.getLLMConfig).mockImplementation(async () => ({
      provider: 'openai', model, effort, available_models: [],
    }) as never);
    vi.mocked(api.setLLMConfig).mockImplementation(async (_provider, nextModel, nextEffort) => {
      model = nextModel;
      effort = nextEffort ?? effort;
      return { provider: 'openai', model, effort, available_models: [] } as never;
    });

    await ouvrir('ai');
    const modelSelect = screen.getByLabelText('Modèle');
    const effortSelect = screen.getByLabelText('Effort de raisonnement');
    await waitFor(() => expect(effortSelect).toHaveValue('xhigh'));

    fireEvent.change(modelSelect, { target: { value: 'gpt-5.6-luna' } });

    await waitFor(() => expect(api.setLLMConfig).toHaveBeenCalledWith('openai', 'gpt-5.6-luna', 'auto'));
    await waitFor(() => expect(modelSelect).toHaveValue('gpt-5.6-luna'));
    await waitFor(() => expect(effortSelect).toHaveValue('auto'));
    expect(screen.queryByRole('option', { name: /Très élevé/ })).toBeNull();

    fireEvent.change(modelSelect, { target: { value: 'gpt-6.1-sol' } });
    await waitFor(() => expect(api.setLLMConfig).toHaveBeenLastCalledWith('openai', 'gpt-6.1-sol', 'auto'));
    await waitFor(() => expect(modelSelect).toHaveValue('gpt-6.1-sol'));
    await waitFor(() => expect(effortSelect).toHaveValue('auto'));
  });
});

it('retrouve Très élevé après un aller-retour par GPT-6.2', async () => {
  const api = await import('../../services/api');
  let model = 'gpt-6.1-sol';
  let effort: LLMEffort = 'xhigh';
  vi.mocked(api.getLLMConfig).mockImplementation(async () => ({
    provider: 'openai', model, effort, available_models: [],
  }) as never);
  vi.mocked(api.setLLMConfig).mockImplementation(async (_provider, nextModel, nextEffort) => {
    model = nextModel;
    effort = nextEffort ?? effort;
    return { provider: 'openai', model, effort, available_models: [] } as never;
  });

  await ouvrir('ai');
  const selecteur = screen.getByLabelText('Modèle');
  const niveau = screen.getByLabelText('Effort de raisonnement');
  await waitFor(() => expect(niveau).toHaveValue('xhigh'));
  fireEvent.change(selecteur, { target: { value: 'gpt-6.2-astra' } });
  await waitFor(() => expect(selecteur).toHaveValue('gpt-6.2-astra'));
  expect(niveau).toHaveValue('auto');
  expect(niveau).toBeDisabled();

  fireEvent.change(selecteur, { target: { value: 'gpt-6.1-sol' } });
  await waitFor(() => expect(selecteur).toHaveValue('gpt-6.1-sol'));
  await waitFor(() => expect(niveau).toHaveValue('xhigh'));
  expect(niveau).toBeEnabled();
});

it('B-2062 : Paramètres avertit à côté du dossier sélectionné et laisse le changer', async () => {
  const api = await import('../../services/api');
  await ouvrir('advanced');
  const parcourir = await screen.findByRole('button', { name: 'Parcourir' });
  vi.mocked(open).mockResolvedValueOnce('/Volumes/Externe/Facturation');
  vi.mocked(api.setWorkingDirectory).mockResolvedValueOnce({
    path: '/Volumes/Externe/Facturation',
    exists: true,
    // Le réglage est passé par le moteur, qui renvoie le diagnostic.
    avertissement_facturation: 'THÉRÈSE n’a pas pu créer de lien physique dans ce dossier. Les PDF de devis et de factures peuvent échouer. Choisis un dossier dédié sur le disque interne, par exemple dans Documents.',
  });
  fireEvent.click(parcourir);

  const alerte = await screen.findByRole('alert');
  expect(alerte).toHaveTextContent('Les PDF de devis et de factures peuvent échouer');
  expect(alerte).toHaveTextContent('disque interne');
  expect(parcourir).toBeEnabled();

  vi.mocked(open).mockResolvedValueOnce('/Users/camille/Documents/THÉRÈSE');
  vi.mocked(api.setWorkingDirectory).mockResolvedValueOnce({ path: '/Users/camille/Documents/THÉRÈSE', exists: true });
  fireEvent.click(parcourir);
  await screen.findByText('/Users/camille/Documents/THÉRÈSE');
  expect(alerte).not.toBeInTheDocument();
});

it('P-004 : montre le total mensuel et son détail sans passer en mode Contributeur', async () => {
  const { getEscalationStatus } = await import('../../services/api');
  vi.mocked(getEscalationStatus).mockResolvedValueOnce({
    daily_usage: { date: '2026-11-25', input_tokens: 310, output_tokens: 95, total_tokens: 405, cost_eur: 0.0123,
      input_limit: 2000, output_limit: 1000, input_usage_pct: 15.5, output_usage_pct: 9.5 },
    monthly_usage: { month: '2026-11', input_tokens: 3000, output_tokens: 1200, total_tokens: 4200, cost_eur: 0.1234,
      budget_eur: 10, budget_usage_pct: 1.234 },
    limits: { max_input_tokens: 2000, max_output_tokens: 1000, daily_input_limit: 2000, daily_output_limit: 1000,
      monthly_budget_eur: 10, daily_budget_usd: 5, warn_at_percentage: 80 },
    recent_history_count: 4,
  });
  usePersonalisationStore.setState({ uxMode: 'standard' });
  await ouvrir('ai');

  const consommation = await screen.findByRole('region', { name: 'Consommation des services d’IA' });
  expect(await within(consommation).findByText(/Coût estimé ce mois/)).toHaveTextContent('0.1234 $');
  expect(screen.queryByTestId('settings-tab-advanced')).toBeNull();
  const commande = within(consommation).getByText('Voir le détail de la consommation');
  expect(commande.closest('details')).not.toHaveAttribute('open');
  fireEvent.click(commande);
  expect(commande.closest('details')).toHaveAttribute('open');
  expect(consommation).toHaveTextContent('0.0123 $');
  expect(consommation).toHaveTextContent(/4\s200/);
  expect(screen.queryByRole('spinbutton')).toBeNull();
});
