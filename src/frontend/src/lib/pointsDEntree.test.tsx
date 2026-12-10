/**
 * Garde « ne rien perdre » de la 0.90 (Ludo, 05/12/2026 à 14h11).
 *
 * Elle échoue si une capacité ou une action de la 0.89 n'a plus de point
 * d'entrée : ni dans la barre, ni dans les Outils, ni dans le volet, ni à
 * l'établi, ni par un raccourci. La palette ne suffit pas à elle seule : elle
 * retrouve tout, mais il faut savoir quoi y taper.
 *
 * Trois vérifications :
 * 1. les listes figées de la 0.89 sont toutes couvertes, et les registres
 *    vivants n'ont rien ajouté que la carte ignore ;
 * 2. chaque point d'entrée annoncé dans la barre, les Outils ou à l'établi
 *    est réellement à l'écran (`data-entree`), chaque raccourci annoncé est
 *    réellement écouté ;
 * 3. la palette retrouve chaque capacité et chaque action.
 */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';

import { ConversationCanvasPrototype } from '../components/prototype/ConversationCanvasPrototype';
import { capabilities } from '../components/prototype/CapabilityCenter';
import { APP_ACTIONS } from './actionRegistry';
import { _clearEscapeHandlers } from './escapeStack';
import { useChatStore } from '../stores/chatStore';
import { useNavigationStore } from '../stores/navigationStore';
import { usePanelStore } from '../stores/panelStore';
import { usePersonalisationStore } from '../stores/personalisationStore';
import { deplierLaBarre } from '../test/barreDeLaCoque';
import raccourcisSource from '../hooks/useKeyboardShortcuts.ts?raw';
import {
  ACTIONS_089,
  CAPACITES_089,
  ENTREES_DES_ACTIONS,
  ENTREES_DES_CAPACITES,
  type PointDEntree,
} from './pointsDEntree';

/** Un point d'entrée autre que la palette : ce qui se voit ou se tape sans chercher. */
const horsPalette = (points: PointDEntree[]) => points.filter((p) => p.lieu !== 'palette');

/** Les lieux que la coque montre à l'écran (barre, Outils, Connecteurs, volet, établi). */
const LIEUX_A_L_ECRAN = new Set(['barre', 'outils', 'connecteurs', 'volet', 'etabli']);

function monter() {
  window.history.replaceState({}, '', '/?interface=conversation-canvas');
  render(<ConversationCanvasPrototype />);
  // Q10 et Q2 (05/12) : rubriques, Connecteurs et Outils sont repliés par défaut.
  deplierLaBarre();
}

describe('Ne rien perdre : la carte couvre toute la 0.89', () => {
  it('chaque capacité de la 0.89 a au moins un point d’entrée hors de la palette', () => {
    const orphelines = CAPACITES_089.filter((id) => horsPalette(ENTREES_DES_CAPACITES[id] ?? []).length === 0);
    expect(orphelines, 'capacité(s) sans place dans la 0.90').toEqual([]);
  });

  it('chaque action de la palette de la 0.89 a au moins un point d’entrée', () => {
    const orphelines = ACTIONS_089.filter((id) => (ENTREES_DES_ACTIONS[id] ?? []).length === 0);
    expect(orphelines, 'action(s) sans place dans la 0.90').toEqual([]);
  });

  it('les registres vivants ne contiennent rien que la carte ignore', () => {
    const capacitesInconnues = capabilities.map((c) => c.id).filter((id) => !(id in ENTREES_DES_CAPACITES));
    const actionsInconnues = APP_ACTIONS.map((a) => a.id).filter((id) => !(id in ENTREES_DES_ACTIONS));
    expect(capacitesInconnues, 'capacité ajoutée sans point d’entrée déclaré').toEqual([]);
    expect(actionsInconnues, 'action ajoutée sans point d’entrée déclaré').toEqual([]);
  });

  it('aucune capacité ni action de la 0.89 n’a disparu des registres', () => {
    const ids = new Set(capabilities.map((c) => c.id));
    const actions = new Set(APP_ACTIONS.map((a) => a.id));
    expect(CAPACITES_089.filter((id) => !ids.has(id)), 'capacité retirée du registre').toEqual([]);
    expect(ACTIONS_089.filter((id) => !actions.has(id)), 'action retirée du registre').toEqual([]);
  });
});

describe('Ne rien perdre : chaque point d’entrée annoncé existe', () => {
  beforeEach(() => {
    useChatStore.setState({ conversations: [], currentConversationId: null, isStreaming: false });
    usePanelStore.setState({ showSettings: false, showCommandPalette: false, showConversationSidebar: false });
    useNavigationStore.setState(useNavigationStore.getInitialState());
    usePersonalisationStore.setState({ modulesMasques: [], barreRepliee: false, skipDashboard: false });
    _clearEscapeHandlers();
  });

  it('chaque entrée annoncée dans la barre, les Outils, le volet ou à l’établi est à l’écran', () => {
    monter();
    const presentes = new Set(
      Array.from(document.querySelectorAll('[data-entree]')).map((n) => n.getAttribute('data-entree')),
    );
    const manquantes: string[] = [];
    const toutes = [...Object.entries(ENTREES_DES_CAPACITES), ...Object.entries(ENTREES_DES_ACTIONS)];
    for (const [id, points] of toutes) {
      for (const point of points) {
        if (!LIEUX_A_L_ECRAN.has(point.lieu) || !point.entree) continue;
        if (!presentes.has(point.entree)) manquantes.push(`${id} -> ${point.lieu}:${point.entree}`);
      }
    }
    expect(manquantes).toEqual([]);
  });

  it('repliée, la barre garde les mêmes entrées', () => {
    usePersonalisationStore.setState({ barreRepliee: true });
    window.history.replaceState({}, '', '/?interface=conversation-canvas');
    render(<ConversationCanvasPrototype />);
    // Rubriques et Outils restent des groupes, ouvrables à côté de l'icône.
    const groupes = new Set(
      Array.from(document.querySelectorAll('[data-entree^="groupe:"]')).map((n) => n.getAttribute('data-entree')),
    );
    expect(groupes.has('groupe:rubriques')).toBe(true);
    expect(groupes.has('groupe:outils')).toBe(true);
    // Les rubriques ouvertes à côté montrent tout, Connecteurs déplié sous son nom.
    fireEvent.click(document.querySelector('[data-entree="groupe:rubriques"]') as HTMLElement);
    const presentes = new Set(
      Array.from(document.querySelectorAll('[data-entree]')).map((n) => n.getAttribute('data-entree')),
    );
    const attendues = new Set<string>();
    for (const points of [...Object.values(ENTREES_DES_CAPACITES), ...Object.values(ENTREES_DES_ACTIONS)]) {
      for (const point of points) {
        if ((point.lieu === 'barre' || point.lieu === 'connecteurs') && point.entree) attendues.add(point.entree);
      }
    }
    expect([...attendues].filter((e) => !presentes.has(e))).toEqual([]);
  });

  it('chaque raccourci annoncé est écouté par la coque', () => {
    const forme: Record<string, RegExp> = {
      'Ctrl+N': /key === 'n'/, 'Ctrl+B': /key === 'b'/, 'Ctrl+T': /key === 't'/, 'Ctrl+P': /key === 'p'/,
      'Ctrl+I': /key === 'i'/, 'Ctrl+O': /key === 'o'/, 'Ctrl+D': /key === 'd'/, 'Ctrl+M': /key === 'm'/,
      'Ctrl+E': /key === 'e'/, 'Ctrl+Maj+C': /key === 'c'/, 'Ctrl+Maj+F': /key === 'f'/,
      'Ctrl+,': /key === ','/, 'Ctrl+/': /key === '\/'/,
    };
    const annonces = new Set<string>();
    for (const points of [...Object.values(ENTREES_DES_CAPACITES), ...Object.values(ENTREES_DES_ACTIONS)]) {
      for (const point of points) if (point.lieu === 'raccourci' && point.touches) annonces.add(point.touches);
    }
    const inconnus = [...annonces].filter((t) => !forme[t]);
    expect(inconnus, 'raccourci annoncé sans forme connue').toEqual([]);
    const nonEcoutes = [...annonces].filter((t) => !forme[t].test(raccourcisSource));
    expect(nonEcoutes, 'raccourci annoncé que la coque n’écoute pas').toEqual([]);
  });

  it('la palette retrouve chaque capacité et chaque action', async () => {
    window.history.replaceState({}, '', '/?interface=conversation-canvas');
    render(<ConversationCanvasPrototype />);
    fireEvent.click(screen.getByRole('button', { name: /^Rechercher(Ctrl\+K|⌘K)$/ }));
    const champ = screen.getByRole('combobox', {
      name: 'Rechercher une commande, une capacité, un contact, un projet ou une conversation',
    });
    const introuvables: string[] = [];
    // P-050 : une action déjà portée par une capacité affichée n'est pas
    // proposée une seconde fois ; la carte de la capacité vaut alors entrée.
    const porteePar = (actionId: string) => capabilities
      .filter((c) => c.destination?.kind === 'action' && c.destination.action === actionId)
      .map((c) => c.titrePalette ?? c.title);
    const cherches = [
      ...capabilities.flatMap((c) => {
        const titrePalette = c.titrePalette ?? c.title;
        return [...new Set([c.title, titrePalette])].map((titre) => ({ id: c.id, titre, acceptes: [titrePalette] }));
      }),
      ...APP_ACTIONS.map((a) => ({ id: a.id, titre: a.label, acceptes: [a.label, ...porteePar(a.id)] })),
    ];
    for (const { id, titre, acceptes } of cherches) {
      await act(async () => { fireEvent.change(champ, { target: { value: titre } }); });
      const options = screen.queryAllByRole('option').map((o) => o.textContent ?? '');
      if (!options.some((texte) => acceptes.some((t) => texte.includes(t)))) introuvables.push(`${id} (« ${titre} »)`);
    }
    expect(introuvables, JSON.stringify(introuvables)).toEqual([]);
  });

  it('« Pipeline » ouvre l’onglet Pipeline depuis le résultat Prospects et opportunités', async () => {
    window.history.replaceState({}, '', '/?interface=conversation-canvas');
    render(<ConversationCanvasPrototype />);
    fireEvent.click(screen.getByRole('button', { name: /^Rechercher(Ctrl\+K|⌘K)$/ }));
    const champ = screen.getByRole('combobox', {
      name: 'Rechercher une commande, une capacité, un contact, un projet ou une conversation',
    });
    await act(async () => { fireEvent.change(champ, { target: { value: 'Pipeline' } }); });
    const resultat = screen.getByRole('option', { name: /^Prospects et opportunités/ });
    fireEvent.click(resultat);
    const volet = await screen.findByTestId('volet-de-vue');
    expect(await within(volet).findByRole('tab', { name: 'Pipeline', selected: true })).toBeVisible();
  });
});
