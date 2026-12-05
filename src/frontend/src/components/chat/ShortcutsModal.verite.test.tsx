/**
 * La fiche des raccourcis ne doit annoncer que des raccourcis qui existent.
 *
 * Inventaire des capacités du 13/08/2026 : quatre raccourcis étaient annoncés
 * sans aucun gestionnaire dans le code (⌘⌫ « Effacer la conversation »,
 * ⌘⇧P « Nouveau projet », ⌘⇧O « Ouvrir un dossier », ⌘S « Sauvegarder »), et
 * deux raccourcis réels et fonctionnels n'y figuraient pas (⌘, pour les
 * Paramètres, ⌘⇧D pour le mode démonstration — ce dernier n'ayant aucun autre
 * chemin d'accès).
 *
 * Une fiche d'aide qui ment est pire que pas de fiche : l'utilisateur essaie,
 * rien ne se passe, et il conclut que l'application est cassée.
 *
 * Le test lit le code du gestionnaire de clavier et vérifie que chaque touche
 * annoncée y est réellement traitée. Il ne remplace pas une source unique — ce
 * sera l'objet du manifeste de capacités — mais il empêche la dérive d'ici là.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';
import { SHORTCUT_GROUPS, TOUCHES_DICTEE_CHAT, TOUCHES_DICTEE_CHAT_ARIA } from '../../lib/raccourcisAnnonces';
import { LIBELLES_DU_VOLET, VUES_DU_VOLET } from '../prototype/surfacesDeLaCoque';

const ici = dirname(fileURLToPath(import.meta.url));
const sourceDuHook = readFileSync(
  resolve(ici, '../../hooks/useKeyboardShortcuts.ts'),
  'utf-8',
);
/** La coque est le SEUL point de montage du hook : un raccourci n'existe
 *  réellement que si elle fournit le callback correspondant. */
const sourceDeLaCoque = readFileSync(
  resolve(ici, '../prototype/ConversationCanvasPrototype.tsx'),
  'utf-8',
);

/** Touches gérées ailleurs que dans le hook (composeur, navigateur, volet). */
const RACCOURCIS_DU_VOLET = ['⌘ + 1', '⌘ + 2', '⌘ + 3', '⌘ + 4', '⌘ + 5'];
const HORS_HOOK = new Set(['↵', '⇧ + ↵', TOUCHES_DICTEE_CHAT, ...RACCOURCIS_DU_VOLET]);

/** Traduit « ⌘ + ⇧ + C » en la condition qu'on doit trouver dans le hook. */
function toucheDe(raccourci: string): string | null {
  const dernier = raccourci.split('+').pop()?.trim() ?? '';
  if (dernier === 'Échap') return 'escape';
  if (dernier === ',') return ',';
  if (dernier === '/') return '/';
  if (dernier === '↵') return 'enter';
  if (/^[A-Z]$/.test(dernier)) return dernier.toLowerCase();
  return null;
}

/** Nom du callback invoqué par la branche qui traite cette touche, s'il y en a
 *  un. Le hook n'est qu'une offre de créneaux : c'est la coque qui les remplit. */
function rappelInvoque(touche: string): string | null {
  const lignes = sourceDuHook.split('\n');
  const debut = lignes.findIndex(
    (l) => l.includes(`=== '${touche}'`) || l.includes(`key === '${touche}'`),
  );
  if (debut === -1) return null;
  for (const ligne of lignes.slice(debut, debut + 8)) {
    const trouve = ligne.match(/handlers\.(on[A-Za-z]+)\?\./);
    if (trouve) return trouve[1];
  }
  return null;
}

describe('la fiche des raccourcis dit la vérité', () => {
  const annonces = SHORTCUT_GROUPS.flatMap((g) =>
    g.shortcuts.map((s) => ({ ...s, groupe: g.title })),
  );

  it('annonce au moins une vingtaine de raccourcis', () => {
    expect(annonces.length).toBeGreaterThan(15);
  });

  it.each(annonces.filter((s) => !HORS_HOOK.has(s.keys)))(
    'le raccourci $keys ($description) a un gestionnaire',
    ({ keys, description }) => {
      const touche = toucheDe(keys);
      expect(touche, `touche non interprétable : ${keys}`).not.toBeNull();

      const traitee =
        sourceDuHook.includes(`=== '${touche}'`) ||
        sourceDuHook.includes(`key === '${touche}'`);

      expect(
        traitee,
        `« ${description} » (${keys}) est annoncé à l'utilisateur mais aucun ` +
          `gestionnaire ne traite cette touche : il essaiera, rien ne se passera`,
      ).toBe(true);

      // Contre-vérification de la revue : ⌘O avait bien une branche dans le
      // hook, mais la coque ne fournissait jamais `onOpenFile`. Le raccourci
      // était donc mort en situation réelle, et la première version de ce test
      // le laissait passer. Une branche sans callback ne prouve rien.
      const rappel = touche ? rappelInvoque(touche) : null;
      if (rappel) {
        expect(
          sourceDeLaCoque.includes(rappel),
          `« ${description} » (${keys}) a bien une branche dans le hook, mais ` +
            `la coque ne fournit jamais « ${rappel} » : le raccourci est mort`,
        ).toBe(true);
      }
    },
  );

  it('0.90 : ⌘ + 1 à 5 suivent les cinq boutons du volet, dans leur ordre, et la coque les écoute', () => {
    const groupe = SHORTCUT_GROUPS.find((g) => g.title === 'Volet de droite');
    expect(groupe?.shortcuts.slice(0, 5).map((s) => s.keys)).toEqual(RACCOURCIS_DU_VOLET);
    expect(groupe?.shortcuts.slice(0, 5).map((s) => s.description.replace(' dans le volet', ''))).toEqual(
      VUES_DU_VOLET.map((vue) => LIBELLES_DU_VOLET[vue]),
    );
    expect(sourceDeLaCoque).toMatch(/\['1', '2', '3', '4', '5'\]\.indexOf\(event\.key\)/);
    expect(sourceDeLaCoque).toMatch(/basculerLeVoletRef\.current\(VUES_DU_VOLET\[rang\]\)/);
  });

  it('annonce les raccourcis réels qui étaient tus', () => {
    const touches = annonces.map((s) => s.keys);

    // ⌘⇧D n'a aucun autre chemin d'accès que ce raccourci : le taire le rendait
    // inatteignable.
    expect(touches).toContain('⌘ + ⇧ + D');
    expect(touches).toContain('⌘ + ,');
  });

  it('annonce la dictée locale et l’active dans le composeur', () => {
    const sourceDuComposeur = readFileSync(resolve(ici, 'ChatInput.tsx'), 'utf-8');
    expect(annonces.find(({ keys }) => keys === TOUCHES_DICTEE_CHAT)?.groupe).toBe('Chat');
    expect(TOUCHES_DICTEE_CHAT).toBe('Ctrl + Maj + F8');
    expect(TOUCHES_DICTEE_CHAT_ARIA).toBe('Control+Shift+F8');
    expect(sourceDuComposeur).toMatch(/<VoiceDictationButton[\s\S]*?\braccourciLocal\b/);
  });
});
