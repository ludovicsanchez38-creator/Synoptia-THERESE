/**
 * B-129 : les deux routes CalDAV n'avaient aucune surface cliente.
 *
 * `POST /api/calendar/calendars/caldav-setup` et `.../caldav-test` existent
 * depuis longtemps, et la création d'un calendrier `provider_type=caldav`
 * répond même un 400 qui RENVOIE l'utilisateur vers `caldav-setup`. Or aucun
 * fichier de `src/frontend/src` ne mentionnait ces routes : le message
 * d'erreur désignait une porte qui n'existait pas côté client, et personne ne
 * pouvait brancher un calendrier CalDAV depuis l'application.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { CalDAVSection } from './CalDAVSection';

const apiMocks = vi.hoisted(() => ({
  testCaldavConnection: vi.fn(),
  setupCaldavCalendars: vi.fn(),
}));

vi.mock('../../services/api/calendar', async () => {
  const actual = await vi.importActual<typeof import('../../services/api/calendar')>(
    '../../services/api/calendar',
  );
  return {
    ...actual,
    testCaldavConnection: apiMocks.testCaldavConnection,
    setupCaldavCalendars: apiMocks.setupCaldavCalendars,
  };
});

function remplirLeFormulaire() {
  fireEvent.change(screen.getByLabelText(/Adresse du serveur/i), {
    target: { value: 'https://cloud.exemple.fr/remote.php/dav' },
  });
  fireEvent.change(screen.getByLabelText(/Identifiant/i), {
    target: { value: 'ludo' },
  });
  fireEvent.change(screen.getByLabelText(/Mot de passe/i), {
    target: { value: 'motdepasse-application' },
  });
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe('B-129 : brancher un calendrier CalDAV depuis les Réglages', () => {
  it.each([
    {
      action: 'Tester la connexion', attend: 'Vérification de la connexion…',
      type: 'test', noms: ['Atelier'], resultat: '1 calendrier trouvé',
    },
    {
      action: 'Tester la connexion', attend: 'Vérification de la connexion…',
      type: 'test', noms: [], resultat: 'ce serveur n’expose aucun calendrier',
    },
    {
      action: 'Enregistrer', attend: 'Import des calendriers…',
      type: 'import', noms: ['Atelier', 'Réunions'], resultat: '2 calendriers importés',
    },
    {
      action: 'Enregistrer', attend: 'Import des calendriers…',
      type: 'import', noms: [], resultat: 'aucun calendrier n’a été importé',
    },
  ])('annonce « $resultat » dans le statut déjà présent', async ({ action, attend, type, noms, resultat }) => {
    render(<CalDAVSection />);
    const statuts = screen.getAllByRole('status');
    expect(statuts).toHaveLength(2);
    const statut = statuts[type === 'test' ? 0 : 1];
    expect(statut).toBeEmptyDOMElement();
    expect(statut).toHaveAttribute('aria-atomic', 'true');
    remplirLeFormulaire();

    let terminer!: () => void;
    const attente = new Promise<void>((resolve) => { terminer = resolve; });
    const calendriers = noms.map((nom) => ({ id: nom, name: nom, summary: nom }));
    const demande = type === 'test' ? apiMocks.testCaldavConnection : apiMocks.setupCaldavCalendars;
    demande.mockImplementationOnce(async () => {
      await attente;
      return type === 'test' ? { success: true, calendars: calendriers } : calendriers;
    });

    const bouton = screen.getByRole('button', { name: action });
    bouton.focus();
    fireEvent.click(bouton);
    const annoncePendantAttente = statut.textContent;
    await act(async () => { terminer(); });

    expect(annoncePendantAttente).toBe(attend);
    expect(screen.getAllByRole('status')).toEqual(statuts);
    expect(statut).toHaveTextContent(resultat);
    expect(bouton).toHaveFocus();
    expect(demande).toHaveBeenCalledTimes(1);
    if (type === 'test' && noms.length > 0) {
      const liste = screen.getByRole('list');
      expect(liste).toHaveTextContent(noms[0]);
      expect(statut).not.toContainElement(liste);
    }
  });

  it.each(['test', 'import'] as const)('garde le clavier pendant l’opération CalDAV « %s »', async (operation) => {
    let terminer!: () => void;
    const attente = new Promise<void>((resolve) => { terminer = resolve; });
    const demande = operation === 'test' ? apiMocks.testCaldavConnection : apiMocks.setupCaldavCalendars;
    demande.mockImplementationOnce(async () => {
      await attente;
      if (operation === 'import') throw new Error('Connexion refusée.');
      return { success: true, calendars: [{ id: 'atelier', name: 'Atelier' }] };
    });

    render(<CalDAVSection />);
    remplirLeFormulaire();
    const tester = screen.getByRole('button', { name: 'Tester la connexion' });
    const enregistrer = screen.getByRole('button', { name: 'Enregistrer' });
    const bouton = operation === 'test' ? tester : enregistrer;
    bouton.focus();
    fireEvent.click(bouton);

    expect(bouton).toHaveFocus();
    for (const action of [tester, enregistrer]) {
      expect(action).not.toHaveAttribute('disabled');
      expect(action).toHaveAttribute('aria-disabled', 'true');
      fireEvent.click(action);
    }
    expect(apiMocks.testCaldavConnection).toHaveBeenCalledTimes(operation === 'test' ? 1 : 0);
    expect(apiMocks.setupCaldavCalendars).toHaveBeenCalledTimes(operation === 'import' ? 1 : 0);

    await act(async () => { terminer(); });
    expect(bouton).toHaveFocus();
    expect(tester).toBeEnabled();
    expect(enregistrer).toBeEnabled();
    expect(tester).not.toHaveAttribute('aria-disabled', 'true');
    expect(enregistrer).not.toHaveAttribute('aria-disabled', 'true');
    if (operation === 'test') {
      expect(screen.getByText('Atelier')).toBeInTheDocument();
    } else {
      expect(screen.getByRole('alert')).toHaveTextContent('Connexion refusée.');
    }
  });

  it('teste la connexion et annonce les calendriers trouvés', async () => {
    apiMocks.testCaldavConnection.mockResolvedValue({
      success: true,
      message: 'Connected successfully. Found 2 calendar(s).',
      calendars: [
        { id: 'perso', name: 'Personnel' },
        { id: 'pro', name: 'Professionnel' },
      ],
    });

    render(<CalDAVSection />);
    remplirLeFormulaire();
    fireEvent.click(screen.getByRole('button', { name: /Tester/i }));

    await waitFor(() => {
      expect(apiMocks.testCaldavConnection).toHaveBeenCalledWith({
        url: 'https://cloud.exemple.fr/remote.php/dav',
        username: 'ludo',
        password: 'motdepasse-application',
      });
    });
    expect(await screen.findByText('Personnel')).toBeInTheDocument();
    expect(screen.getByText('Professionnel')).toBeInTheDocument();
  });

  it.each([
    [/Adresse du serveur/i, 'https://autre.exemple.fr/dav'],
    [/Identifiant/i, 'autre-compte'],
    [/Mot de passe/i, 'autre-mot-de-passe-fictif'],
  ] as const)('retire le résultat du test quand le champ %s change', async (libelle, valeur) => {
    apiMocks.testCaldavConnection.mockResolvedValueOnce({
      success: true,
      calendars: [{ id: 'initial', name: 'Agenda initial' }],
    });
    render(<CalDAVSection />);
    remplirLeFormulaire();
    fireEvent.click(screen.getByRole('button', { name: /Tester/i }));
    await screen.findByText('Agenda initial');

    fireEvent.change(screen.getByLabelText(libelle), { target: { value: valeur } });

    expect(screen.queryByText('Agenda initial')).not.toBeInTheDocument();
    expect(apiMocks.testCaldavConnection).toHaveBeenCalledTimes(1);
  });

  it.each(['succès', 'refus', 'exception'] as const)('écarte le %s d’un test dont l’adresse a changé', async (issue) => {
    let terminer!: () => void;
    const attente = new Promise<void>((resolve) => { terminer = resolve; });
    apiMocks.testCaldavConnection.mockImplementationOnce(async () => {
      await attente;
      if (issue === 'exception') throw new Error('Délai du serveur initial dépassé.');
      if (issue === 'refus') return { success: false, message: 'Refus du serveur initial.' };
      return { success: true, calendars: [{ id: 'initial', name: 'Agenda initial' }] };
    });
    render(<CalDAVSection />);
    remplirLeFormulaire();
    const tester = screen.getByRole('button', { name: /Tester/i });
    fireEvent.click(tester);
    const adresse = screen.getByLabelText(/Adresse du serveur/i);
    const nouvelleAdresse = 'https://autre.exemple.fr/dav';
    fireEvent.change(adresse, { target: { value: nouvelleAdresse } });

    await act(async () => { terminer(); });

    expect(screen.queryByText('Agenda initial')).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    apiMocks.testCaldavConnection.mockResolvedValueOnce({
      success: true,
      calendars: [{ id: 'autre', name: 'Nouvel agenda' }],
    });
    fireEvent.click(tester);
    expect(await screen.findByText('Nouvel agenda')).toBeInTheDocument();
    expect(apiMocks.testCaldavConnection).toHaveBeenCalledTimes(2);
    expect(apiMocks.testCaldavConnection).toHaveBeenLastCalledWith(expect.objectContaining({ url: nouvelleAdresse }));
  });

  it('un test qui échoue est dit, et rien n’est enregistré', async () => {
    apiMocks.testCaldavConnection.mockResolvedValue({
      success: false,
      message: 'Connection failed: 401 Unauthorized',
      calendars: [],
    });

    render(<CalDAVSection />);
    remplirLeFormulaire();
    fireEvent.click(screen.getByRole('button', { name: /Tester/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/401/);
    expect(apiMocks.setupCaldavCalendars).not.toHaveBeenCalled();
  });

  it('enregistrer importe les calendriers par la route caldav-setup', async () => {
    apiMocks.setupCaldavCalendars.mockResolvedValue([
      { id: 'c1', summary: 'Personnel', provider: 'caldav' },
    ]);

    render(<CalDAVSection />);
    remplirLeFormulaire();
    fireEvent.click(screen.getByRole('button', { name: /Enregistrer/i }));

    await waitFor(() => {
      expect(apiMocks.setupCaldavCalendars).toHaveBeenCalledWith({
        url: 'https://cloud.exemple.fr/remote.php/dav',
        username: 'ludo',
        password: 'motdepasse-application',
      });
    });
    expect(await screen.findByText(/1 calendrier/i)).toBeInTheDocument();
  });

  it.each(['import', 'vide', 'refus'] as const)('remplace le résultat du test par le résultat de l’enregistrement (%s)', async (issue) => {
    apiMocks.testCaldavConnection.mockResolvedValueOnce({
      success: true,
      calendars: [{ id: 'initial', name: 'Agenda du test' }],
    });
    let terminer!: () => void;
    const attente = new Promise<void>((resolve) => { terminer = resolve; });
    apiMocks.setupCaldavCalendars.mockImplementationOnce(async () => {
      await attente;
      if (issue === 'refus') throw new Error('Connexion refusée.');
      return issue === 'vide' ? [] : [{ id: 'autre', summary: 'Agenda importé' }];
    });
    const apresImport = vi.fn();
    render(<CalDAVSection apresImport={apresImport} />);
    remplirLeFormulaire();
    fireEvent.click(screen.getByRole('button', { name: 'Tester la connexion' }));
    await screen.findByText('Agenda du test');

    fireEvent.click(screen.getByRole('button', { name: 'Enregistrer' }));
    const ancienResultatPendantImport = screen.queryByText('Agenda du test');
    expect(screen.getByText('Import des calendriers…')).toBeInTheDocument();
    await act(async () => { terminer(); });

    expect(ancienResultatPendantImport).toBeNull();
    expect(screen.queryByText('Agenda du test')).not.toBeInTheDocument();
    expect(screen.queryByText(/1 calendrier trouvé/)).not.toBeInTheDocument();
    const resultat = issue === 'import' ? '1 calendrier importé.'
      : issue === 'vide' ? /aucun calendrier n’a été importé/ : 'Connexion refusée.';
    expect(screen.getByText(resultat)).toBeInTheDocument();
    expect(apresImport).toHaveBeenCalledTimes(issue === 'import' ? 1 : 0);
  });

  it('un enregistrement refusé par le serveur est dit', async () => {
    apiMocks.setupCaldavCalendars.mockRejectedValue(
      new Error('Connection failed: 403 Forbidden'),
    );

    render(<CalDAVSection />);
    remplirLeFormulaire();
    fireEvent.click(screen.getByRole('button', { name: /Enregistrer/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/403/);
  });

  it('le mot de passe n’est pas affiché en clair', () => {
    render(<CalDAVSection />);
    expect(screen.getByLabelText(/Mot de passe/i)).toHaveAttribute('type', 'password');
  });

  it('la section est bien montée dans les Réglages (une porte orpheline n’en est pas une)', async () => {
    const { readFileSync } = await import('node:fs');
    const { resolve } = await import('node:path');
    const connecteurs = readFileSync(
      resolve(process.cwd(), 'src/components/settings/ConnecteursServices.tsx'),
      'utf-8',
    );
    const reglages = readFileSync(
      resolve(process.cwd(), 'src/components/settings/SettingsModal.tsx'),
      'utf-8',
    );
    expect(connecteurs).toContain('<CalDAVSection');
    expect(connecteurs).toContain("from './CalDAVSection'");
    expect(reglages).toContain('<ConnecteursServices');
  });
});
