/**
 * DA « Application affinée », lot 8 : l'écran Agenda
 * (`docs/plans/2026-09-11-da-lot8-agenda-design.md`, § 9).
 * Mêmes données, mêmes états, mêmes destinations.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useCalendarStore } from '../../stores/calendarStore';
import { useEmailStore } from '../../stores/emailStore';
import reponseGoogle403 from './fixtures/googleCalendar403.json';

const api = vi.hoisted(() => ({
  getEmailAuthStatus: vi.fn(),
  listCalendars: vi.fn(),
  listEvents: vi.fn(),
  syncCalendar: vi.fn(),
}));

vi.mock('../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return {
    ...reel,
    getEmailAuthStatus: (...a: unknown[]) => api.getEmailAuthStatus(...a),
    listCalendars: (...a: unknown[]) => api.listCalendars(...a),
    listEvents: (...a: unknown[]) => api.listEvents(...a),
    syncCalendar: (...a: unknown[]) => api.syncCalendar(...a),
  };
});

import { CalendarPanel } from './CalendarPanel';

const CAUSE_403 = reponseGoogle403.body.message;

const AGENDA_LOCAL = {
  id: 'cal-1',
  account_id: null,
  summary: 'Agenda Atelier',
  description: null,
  timezone: 'Europe/Paris',
  primary: true,
  provider: 'local',
  synced_at: null,
} as never;

const AGENDA_CALDAV = { ...(AGENDA_LOCAL as object), id: 'cal-2', summary: 'Agenda CalDAV', provider: 'caldav', primary: false } as never;

const RENDEZ_VOUS = {
  id: 'evt-1',
  calendar_id: 'cal-1',
  summary: 'Séance 1 · Garage Benali',
  description: null,
  location: 'sur place',
  start_datetime: '2026-09-02T09:00:00',
  end_datetime: '2026-09-02T10:30:00',
  start_date: null,
  end_date: null,
  all_day: false,
  attendees: null,
  recurrence: null,
  status: 'confirmed',
  synced_at: null,
} as never;

function semer(etat: Record<string, unknown> = {}) {
  useCalendarStore.setState({
    calendars: [AGENDA_LOCAL],
    currentCalendarId: 'cal-1',
    events: [RENDEZ_VOUS],
    currentEventId: null,
    isEventFormOpen: false,
    viewMode: 'week',
    selectedDate: new Date(2026, 8, 2),
    draftEvent: {},
    showCancelled: false,
    searchQuery: '',
    lastSyncAt: null,
    ...etat,
  } as never);
}

async function monter() {
  const rendu = render(<CalendarPanel standalone />);
  // `{ selector: 'p' }` : le formulaire porte un `<label>Agenda</label>`, et
  // un `getByText` nu se mettrait à trouver deux nœuds le jour où le panneau
  // s'ouvrirait directement sur lui.
  await waitFor(() => expect(screen.getByText('Agenda', { selector: 'p' })).toBeInTheDocument());
  for (let tour = 0; tour < 6; tour++) {
    await act(async () => { await Promise.resolve(); });
  }
  return rendu;
}

const FICHIERS = ['CalendarPanel.tsx', 'CalendarView.tsx', 'EventForm.tsx', 'EventDetail.tsx'];

function source(fichier: string): string {
  return readFileSync(join(__dirname, fichier), 'utf8');
}

/** Les classes d'un nœud, `className` d'un SVG compris. */
function classesDUnNoeud(n: Element): string {
  const brut = (n as HTMLElement).className;
  if (typeof brut === 'string') return brut;
  const svg = (n as SVGElement).className;
  return typeof svg === 'object' && svg && 'baseVal' in svg ? svg.baseVal : '';
}

/** Tout nœud du sous-arbre d'un interactif qui porte `text-xs` : le plancher
 *  des interactifs est 14 px (§ 9, garde 6). */
function textesMinusculesDansUnInteractif(racine: HTMLElement): string[] {
  const fautifs: string[] = [];
  for (const interactif of racine.querySelectorAll('button, a, input, select, textarea, [role="button"]')) {
    const visiter = (n: Element) => {
      if (/\btext-xs\b/.test(classesDUnNoeud(n))) fautifs.push(classesDUnNoeud(n).slice(0, 80));
      for (const enfant of Array.from(n.children)) visiter(enfant);
    };
    visiter(interactif);
  }
  return fautifs;
}

function boutonsNommes(racine: HTMLElement, nom: string): HTMLButtonElement[] {
  return ([...racine.querySelectorAll('button')] as HTMLButtonElement[]).filter(
    (b) => (b.textContent?.trim() ?? '') === nom || b.getAttribute('aria-label') === nom,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(fetch).mockReset();
  api.getEmailAuthStatus.mockResolvedValue({ authenticated: false, accounts: [] });
  api.listCalendars.mockResolvedValue([AGENDA_LOCAL]);
  api.listEvents.mockResolvedValue([RENDEZ_VOUS]);
  api.syncCalendar.mockResolvedValue({ synced_at: '2026-09-11T10:00:00Z' });
  semer();
  useEmailStore.setState({ accounts: [], currentAccountId: null, needsReauth: false } as never);
});

describe('lot 8 (1) : les crochets de test survivent', () => {
  it('la racine garde `calendar-panel`', async () => {
    await monter();
    expect(screen.getByTestId('calendar-panel')).toBeInTheDocument();
  });

  it('le bandeau de péremption garde `calendar-stale-warning`', async () => {
    api.listEvents.mockRejectedValue(new Error('réseau injoignable'));
    await monter();
    expect(await screen.findByTestId('calendar-stale-warning')).toBeInTheDocument();
  });
});

describe('lot 8 (2) : les segments de vue', () => {
  it('sont un groupe nommé « Vue de l’agenda » de quatre boutons pressés', async () => {
    await monter();
    const groupe = screen.getByRole('group', { name: "Vue de l'agenda" });
    const boutons = [...groupe.querySelectorAll('button')];
    expect(boutons).toHaveLength(4);
    expect(boutons.map((b) => b.textContent?.trim())).toEqual(['Jour', 'Semaine', 'Mois', 'Liste']);
    expect(boutons.every((b) => b.hasAttribute('aria-pressed'))).toBe(true);
  });

  it('« Semaine » pose `week` et range la fiche', async () => {
    semer({ viewMode: 'month', currentEventId: 'evt-1' });
    await monter();
    fireEvent.click(screen.getByRole('button', { name: 'Semaine' }));
    expect(useCalendarStore.getState().viewMode).toBe('week');
    expect(useCalendarStore.getState().currentEventId).toBeNull();
  });
});

describe('lot 8 (3) : le grand geste', () => {
  // 0.90, lot 4 : un seul style de bouton « Nouveau » dans toutes les vues
  // (BoutonNouveau, plein, taille moyenne) ; le grand geste `lg` est retiré.
  it('« Nouveau rendez-vous » est le bouton Nouveau commun et ouvre le formulaire', async () => {
    await monter();
    const geste = screen.getByRole('button', { name: /Nouveau rendez-vous/ });
    expect(geste).toHaveAttribute('data-bouton-nouveau');
    expect(geste.className).toMatch(/\bh-9\b/);
    fireEvent.click(geste);
    expect(useCalendarStore.getState().isEventFormOpen).toBe(true);
  });
});

describe('lot 8 (4) : un seul « Réessayer » à l’écran', () => {
  it('B-1995 requalifié : le 403 du routeur traverse le client HTTP avec les données conservées', async () => {
    const clientHttp = await vi.importActual<typeof import('../../services/api/calendar')>('../../services/api/calendar');
    api.listCalendars.mockImplementation(clientHttp.listCalendars);
    api.listEvents.mockImplementation(clientHttp.listEvents);
    useEmailStore.setState({
      accounts: [{ id: 'compte-403', email: 'agenda@example.test', provider: 'gmail' }] as never,
      currentAccountId: 'compte-403', needsReauth: true,
    });
    // Ce corps est vérifié contre les routes réelles par test_b1995_contrat_erreur_google.py.
    vi.mocked(fetch).mockImplementation(async (url) => {
      const chemin = new URL(String(url)).pathname;
      if (chemin === '/api/calendar/calendars') {
        return new Response(JSON.stringify(reponseGoogle403.body), { status: reponseGoogle403.status });
      }
      if (chemin === '/api/calendar/events') {
        return new Response(JSON.stringify({ message: 'réseau injoignable' }), { status: 503 });
      }
      throw new Error(`Appel inattendu : ${chemin}`);
    });
    await monter();
    await waitFor(() => expect(screen.getByTestId('calendar-stale-warning')).toHaveTextContent('Données conservées'));

    const bandeau = screen.getByRole('alert');
    expect(bandeau).toHaveTextContent(reponseGoogle403.body.message);
    expect(bandeau).toHaveTextContent('Données conservées');
    expect(bandeau).not.toHaveTextContent('Google Calendar API has not been used');
    expect(screen.queryByRole('button', { name: /Reconnecter/ })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Réessayer' })).toBeEnabled();
    expect(useCalendarStore.getState().events).toEqual([RENDEZ_VOUS]);
    expect(fetch).toHaveBeenCalledWith(expect.stringContaining('/api/calendar/calendars?account_id=compte-403'), expect.anything());
    expect(fetch).toHaveBeenCalledWith(expect.stringContaining('/api/calendar/events?calendar_id=cal-1'), expect.anything());
  });

  it.each(['evenements', 'synchronisation'] as const)('R1 : le 403 HTTP des %s garde le conseil serveur', async (operation) => {
    const clientHttp = await vi.importActual<typeof import('../../services/api/calendar')>('../../services/api/calendar');
    api.listCalendars.mockImplementation(clientHttp.listCalendars);
    api.listEvents.mockImplementation(clientHttp.listEvents);
    api.syncCalendar.mockImplementation(clientHttp.syncCalendar);
    const agendaGoogle = { ...(AGENDA_LOCAL as object), provider: 'google', account_id: 'compte-403' } as never;
    semer({ calendars: [agendaGoogle] });
    useEmailStore.setState({
      accounts: [{ id: 'compte-403', email: 'agenda@example.test', provider: 'gmail' }] as never,
      currentAccountId: 'compte-403', needsReauth: false,
    });
    vi.mocked(fetch).mockImplementation(async (url) => {
      const chemin = new URL(String(url)).pathname;
      if (chemin === '/api/calendar/calendars') return new Response(JSON.stringify([agendaGoogle]));
      if (chemin === '/api/calendar/events' && operation === 'synchronisation') {
        return new Response(JSON.stringify([RENDEZ_VOUS]));
      }
      if (chemin === '/api/calendar/events' || chemin === '/api/calendar/sync') {
        return new Response(JSON.stringify(reponseGoogle403.body), { status: reponseGoogle403.status });
      }
      throw new Error(`Appel inattendu : ${chemin}`);
    });
    await monter();
    if (operation === 'synchronisation') {
      await waitFor(() => expect(api.listEvents).toHaveBeenCalled());
      fireEvent.click(screen.getByRole('button', { name: "Synchroniser l'agenda" }));
    }

    expect(await screen.findByRole('alert')).toHaveTextContent(reponseGoogle403.body.message);
    expect(screen.queryByRole('button', { name: /Reconnecter/ })).not.toBeInTheDocument();
    expect(useCalendarStore.getState().events).toEqual([RENDEZ_VOUS]);
    const route = operation === 'evenements' ? '/api/calendar/events?' : '/api/calendar/sync?';
    expect(fetch).toHaveBeenCalledWith(expect.stringContaining(route), expect.anything());
  });

  it('grille saine : aucun', async () => {
    const { container } = await monter();
    expect(container.querySelector('section[aria-labelledby="agenda-periode"]'), 'la grille est rendue').not.toBeNull();
    expect(boutonsNommes(container, 'Réessayer')).toHaveLength(0);
  });

  it('péremption seule : un seul, et il appelle la synchronisation', async () => {
    api.listEvents.mockRejectedValue(new Error('réseau injoignable'));
    const { container } = await monter();
    const reprises = boutonsNommes(container, 'Réessayer');
    expect(reprises).toHaveLength(1);
    fireEvent.click(reprises[0]);
    await waitFor(() => expect(api.syncCalendar).toHaveBeenCalledTimes(1));
  });

  it('j89-connecteurs-021 : le refus CalDAV laisse visibles le conseil et le rendez-vous conservé', async () => {
    const rendezVous = { ...(RENDEZ_VOUS as object), calendar_id: 'cal-2' } as never;
    const conseil = 'Synchronisation CalDAV impossible. Ouvre « Brancher un agenda » pour vérifier les réglages.';
    semer({ calendars: [AGENDA_CALDAV], currentCalendarId: 'cal-2', events: [rendezVous] });
    api.listCalendars.mockResolvedValue([AGENDA_CALDAV]);
    api.listEvents.mockRejectedValue(new Error(conseil));
    await monter();

    const bandeau = screen.getByRole('alert');
    expect(bandeau).toHaveTextContent('Synchronisation CalDAV impossible. Vérifie la connexion dans « Brancher un agenda ».');
    expect(bandeau).toHaveTextContent(/données conservées/i);
    expect(screen.getByText('Séance 1 · Garage Benali')).toBeVisible();
    expect(screen.getAllByRole('button', { name: 'Réessayer' })).toHaveLength(1);

    api.listEvents.mockResolvedValue([rendezVous]);
    fireEvent.click(screen.getByRole('button', { name: 'Réessayer' }));
    await waitFor(() => expect(bandeau).not.toBeInTheDocument());
    expect(screen.getByText('Séance 1 · Garage Benali')).toBeVisible();
  });

  it('403 agendas et péremption : un seul bandeau qui dit les deux, un seul « Réessayer »', async () => {
    api.listCalendars.mockRejectedValue(new Error(CAUSE_403));
    api.listEvents.mockRejectedValue(new Error('réseau injoignable'));
    const { container } = await monter();

    const bandeaux = [...container.querySelectorAll('[role="alert"]')];
    expect(bandeaux, 'un seul bandeau, jamais deux').toHaveLength(1);
    const fusionne = screen.getByTestId('calendar-stale-warning');
    expect(fusionne.textContent, 'le titre explique le refus en français').toContain(CAUSE_403);
    expect(fusionne.textContent, 'le corps dit que les données sont conservées').toMatch(/[Dd]onnées conservées/);
    expect(boutonsNommes(container, 'Réessayer')).toHaveLength(1);
  });

  it('reconnexion : aucun « Réessayer », le geste reste « Reconnecter »', async () => {
    useEmailStore.setState({
      accounts: [{ id: 'compte-google', email: 'agenda@example.test', provider: 'gmail' }] as never,
      currentAccountId: 'compte-google',
    });
    api.listCalendars.mockRejectedValue(new Error('OAuth credentials not found. Please reconnect your account.'));
    const { container } = await monter();
    expect(boutonsNommes(container, 'Réessayer')).toHaveLength(0);
    expect(screen.getByRole('button', { name: /Reconnecter/ })).toBeInTheDocument();
  });

  it('la péremption reste lisible quand le formulaire est ouvert', async () => {
    api.listEvents.mockRejectedValue(new Error('réseau injoignable'));
    semer({ isEventFormOpen: true });
    await monter();
    expect(screen.getByTestId('calendar-stale-warning')).toBeInTheDocument();
  });

  it("l'icône « Synchroniser l'agenda » reste rendue sous un bandeau", async () => {
    api.listEvents.mockRejectedValue(new Error('réseau injoignable'));
    const { container } = await monter();
    expect(boutonsNommes(container, 'Réessayer')).toHaveLength(1);
    expect(screen.getByRole('button', { name: "Synchroniser l'agenda" })).toBeInTheDocument();
  });
});

describe('lot 8 (5) : le lexique porte aussi sur les noms accessibles', () => {
  it('le sélecteur est un `Select` nommé « Agenda affiché »', async () => {
    const { container } = await monter();
    const selecteur = screen.getByLabelText('Agenda affiché');
    expect(selecteur.tagName).toBe('SELECT');
    expect(container.querySelector('select + svg'), 'la flèche de la primitive Select').not.toBeNull();
  });

  it('liste vide : aucune option, et aucun bouton de création (BUG-143)', async () => {
    api.listCalendars.mockResolvedValue([]);
    semer({ calendars: [], currentCalendarId: null, events: [] });
    const { container } = await monter();
    expect(screen.getByLabelText('Agenda affiché').querySelectorAll('option')).toHaveLength(0);
    expect(boutonsNommes(container, 'Créer un agenda')).toHaveLength(0);
    expect(container.textContent).not.toMatch(/[Cc]réer un (agenda|calendrier)/);
  });

  it('plus aucun `aria-label` des quatre fichiers ne dit « Calendrier »', () => {
    for (const fichier of FICHIERS) {
      const fautifs = source(fichier)
        .split('\n')
        .filter((l) => /aria-label=(["'{])[^\n]*[Cc]alendrier/.test(l));
      expect(fautifs, `${fichier} : ${fautifs.join(' | ')}`).toEqual([]);
    }
  });
});

describe('lot 8 (6) : typographie et palette', () => {
  it('aucun `text-xs` dans le sous-arbre d’un interactif', async () => {
    const { container } = await monter();
    const fautifs = textesMinusculesDansUnInteractif(container);
    expect(fautifs, fautifs.join(' | ')).toEqual([]);
  });

  it('la palette du lot est bannie des quatre fichiers, nommément', () => {
    const BANNIES = /\bbg-black\b|\b(bg|text|border)-accent-(cyan|magenta)\b|\b(bg|text|border)-agent-amber\b/;
    for (const fichier of FICHIERS) {
      const fautifs = source(fichier)
        .split('\n')
        .map((ligne, i) => [i + 1, ligne] as const)
        .filter(([, ligne]) => BANNIES.test(ligne))
        .map(([n, ligne]) => `${fichier}:${n} ${ligne.trim().slice(0, 60)}`);
      expect(fautifs, fautifs.join('\n')).toEqual([]);
    }
  });
});

describe('lot 8 (7) : l’overlay', () => {
  it('ne peint plus en noir', () => {
    expect(source('CalendarPanel.tsx')).not.toMatch(/\bbg-black\b/);
    expect(source('CalendarPanel.tsx')).toMatch(/\bbg-bg\/80\b/);
  });
});

describe('lot 8 (8) : le groupe d’actions est poussé à droite', () => {
  it('le parent commun des segments et du grand geste porte `ml-auto`', async () => {
    await monter();
    const groupe = screen.getByRole('group', { name: "Vue de l'agenda" });
    const geste = screen.getByRole('button', { name: /Nouveau rendez-vous/ });
    const parent = groupe.parentElement as HTMLElement;
    expect(parent.contains(geste), 'segments et geste partagent un parent').toBe(true);
    expect(parent.className).toMatch(/\bml-auto\b/);
  });

  it('le repli se déclenche au seuil du lot 1, à 840 px inclus', async () => {
    await monter();
    const parent = screen.getByRole('group', { name: "Vue de l'agenda" }).parentElement as HTMLElement;
    // `Carte.tsx:56` pose `max-[840px]:basis-full` : à 839 px, la largeur de
    // recette de 840 px ne prouvait pas le repli qu'elle est censée prouver.
    expect(parent.className).toMatch(/max-\[840px\]:basis-full/);
    expect(parent.className).not.toMatch(/max-\[839px\]/);
  });
});

describe('lot 8 (12) : la table des vues est typée sur le store', () => {
  it('plus de cast au bord des segments, le type vient du store', () => {
    const src = source('CalendarPanel.tsx');
    expect(
      src,
      'un cast blanchit la table : une faute de frappe dans un `id` compilerait et casserait `choisirVue` en silence',
    ).not.toMatch(/as '(month|week|day|list)'/);
    expect(src, 'le type des vues se dérive du store, il ne se recopie pas').toMatch(
      /ReturnType<typeof useCalendarStore\.getState>\['viewMode'\]/,
    );
  });
});

describe('lot 8 (9) : le pied qui nomme l’agenda courant', () => {
  it('agenda local seul : le nom et le suffixe « aucun agenda en ligne branché »', async () => {
    const { container } = await monter();
    expect(container.textContent).toContain('Agenda local « Agenda Atelier »');
    expect(container.textContent).toContain('aucun agenda en ligne branché');
  });

  it('un CalDAV branché retire le suffixe', async () => {
    api.listCalendars.mockResolvedValue([AGENDA_LOCAL, AGENDA_CALDAV]);
    semer({ calendars: [AGENDA_LOCAL, AGENDA_CALDAV] });
    const { container } = await monter();
    expect(container.textContent, "le pied nomme quand même l'agenda courant").toContain('Agenda local « Agenda Atelier »');
    expect(container.textContent).not.toContain('aucun agenda en ligne branché');
  });

  it('aucun agenda du tout : aucun pied (BUG-143)', async () => {
    api.listCalendars.mockResolvedValue([]);
    semer({ calendars: [], currentCalendarId: null, events: [] });
    const { container } = await monter();
    expect(container.querySelector('section[aria-labelledby="agenda-periode"]'), 'la grille est rendue').not.toBeNull();
    expect(container.textContent).not.toContain('aucun agenda en ligne branché');
    expect(container.textContent).not.toContain('Agenda local');
  });
});

describe('lot 8 (10) : le chargement', () => {
  it('chaque rangée porte deux barres, dont la seconde en `flex-1`', async () => {
    let libere: (v: unknown) => void = () => {};
    api.listCalendars.mockReturnValue(new Promise((r) => { libere = r; }));
    semer({ calendars: [], currentCalendarId: null, events: [] });
    // Un compte déjà là : sans lui, `getEmailAuthStatus` retombe sur une liste
    // vide et coupe le chargement avant que la liste d'agendas n'arrive.
    useEmailStore.setState({
      accounts: [{ id: 'a1', email: 'ludo@example.fr', provider: 'gmail' }],
      currentAccountId: 'a1',
      needsReauth: false,
    } as never);
    const { container } = render(<CalendarPanel standalone />);
    await waitFor(() => expect(container.querySelectorAll('[aria-hidden="true"]').length).toBeGreaterThan(0));

    const rangees = [...container.querySelectorAll('div')].filter(
      (d) => /\bflex items-center gap-2\b/.test(d.className) && d.querySelectorAll('[aria-hidden="true"]').length === 2,
    );
    expect(rangees.length, 'trois rangées de squelette').toBe(3);
    for (const rangee of rangees) {
      const barres = [...rangee.querySelectorAll(':scope > [aria-hidden="true"]')];
      expect(barres).toHaveLength(2);
      expect(barres[1].className, 'le second squelette porte flex-1').toMatch(/\bflex-1\b/);
    }
    expect(screen.getByRole('status').textContent).toMatch(/Chargement de l['’]agenda/);
    await act(async () => { libere([]); });
  });
});

describe('lot 8 (11) : le châssis de la branche « grille »', () => {
  it('la vue et le pied partagent un conteneur `h-full flex flex-col`, le pied est `shrink-0`', async () => {
    const { container } = await monter();
    const vue = container.querySelector('section[aria-labelledby="agenda-periode"]') as HTMLElement;
    expect(vue, 'la vue est une section nommée par la période').not.toBeNull();
    const conteneur = vue.parentElement as HTMLElement;
    expect(conteneur.className).toMatch(/\bh-full\b/);
    expect(conteneur.className).toMatch(/\bflex-col\b/);
    const pied = conteneur.lastElementChild as HTMLElement;
    expect(pied).not.toBe(vue);
    expect(pied.className).toMatch(/\bshrink-0\b/);
    expect(pied.textContent).toContain('Agenda local « Agenda Atelier »');
  });

  it('la zone de contenu garde `flex-1 overflow-hidden`', async () => {
    const { container } = await monter();
    const vue = container.querySelector('section[aria-labelledby="agenda-periode"]') as HTMLElement;
    const zone = (vue.parentElement as HTMLElement).parentElement as HTMLElement;
    expect(zone.className).toMatch(/\bflex-1\b/);
    expect(zone.className).toMatch(/\boverflow-hidden\b/);
  });

  it('le formulaire ne reçoit pas le conteneur de la grille', async () => {
    semer({ isEventFormOpen: true });
    const { container } = await monter();
    expect(screen.getByRole('heading', { level: 3, name: 'Nouveau rendez-vous' }), 'le formulaire est rendu').toBeInTheDocument();
    expect(container.querySelector('section[aria-labelledby="agenda-periode"]')).toBeNull();
    expect(container.textContent).not.toContain('Agenda local « Agenda Atelier »');
  });
});


describe('R4-5 : synchronisation CalDAV sans compte Google', () => {
  it('affiche le conseil du serveur dans le bandeau après un échec', async () => {
    const conseil = "Synchronisation CalDAV impossible. Ouvre Agenda > Calendriers, vérifie ton mot de passe d'application, puis relance la synchronisation.";
    api.listCalendars.mockResolvedValue([AGENDA_CALDAV]);
    semer({ calendars: [AGENDA_CALDAV], currentCalendarId: 'cal-2', events: [] });
    api.listEvents.mockResolvedValue([]);
    api.syncCalendar.mockRejectedValue(new Error(conseil));
    await monter();
    fireEvent.click(screen.getByRole('button', { name: /Synchroniser/i }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(conseil));
    expect(screen.queryByText('Connexion Google expirée.')).not.toBeInTheDocument();
    expect(api.syncCalendar).toHaveBeenCalledWith(undefined);
  });
});
