import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../../services/api/core';
import { ConnecteursServices } from './ConnecteursServices';

const api = vi.hoisted(() => ({
  getEmailAuthStatus: vi.fn(),
  listEmailLabels: vi.fn(),
  listCalendars: vi.fn(),
  setupCaldavCalendars: vi.fn(),
}));

vi.mock('../../services/api/email', () => api);
vi.mock('../../services/api/calendar', () => api);

describe('Connecteurs, reprise de la lecture du profil local', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    api.getEmailAuthStatus.mockReset().mockRejectedValue(new Error('Moteur indisponible'));
    api.listCalendars.mockReset().mockRejectedValue(new Error('Moteur indisponible'));
    api.listEmailLabels.mockReset();
  });

  afterEach(() => vi.useRealTimers());

  it('retrouve le compte Outlook et appelle le fournisseur au clic de vérification', async () => {
    api.getEmailAuthStatus.mockRejectedValueOnce(new Error('Moteur indisponible')).mockResolvedValue({
      connected: true,
      accounts: [{ id: 'microsoft-fictif', email: 'camille@example.invalid', provider: 'microsoft' }],
    });
    api.listCalendars.mockResolvedValue([]);
    api.listEmailLabels.mockRejectedValue(new ApiError(401, 'Unauthorized', 'Compte révoqué'));

    await act(async () => { render(<ConnecteursServices ouvrirAgendas={false} />); });
    const outlook = within(screen.getByRole('region', { name: 'Outlook' }));
    expect(outlook.getByText('Impossible de lire les comptes pour le moment.')).toBeInTheDocument();

    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
    expect(outlook.getByText('camille@example.invalid')).toBeInTheDocument();
    expect(outlook.getByText('Accès à vérifier')).toBeInTheDocument();
    expect(api.listCalendars).toHaveBeenCalledTimes(1);
    expect(api.listEmailLabels).not.toHaveBeenCalled();

    await act(async () => { fireEvent.click(outlook.getByRole('button', { name: 'Vérifier l’accès' })); });
    expect(api.listEmailLabels).toHaveBeenCalledExactlyOnceWith('microsoft-fictif');
    expect(outlook.getByText('À reconnecter')).toBeInTheDocument();
  });

  it('retrouve les agendas externes sans créer de calendrier local', async () => {
    api.getEmailAuthStatus.mockResolvedValue({ connected: false, accounts: [] });
    api.listCalendars.mockRejectedValueOnce(new Error('Moteur indisponible')).mockResolvedValue([
      { id: 'local-fictif', summary: 'Personnel local', provider: 'local' },
      { id: 'agenda-fictif', summary: 'Chantiers', provider: 'caldav' },
    ]);

    await act(async () => { render(<ConnecteursServices ouvrirAgendas={false} />); });
    const agenda = within(screen.getByRole('region', { name: 'Agenda' }));
    expect(agenda.getByText('Impossible de lire les agendas enregistrés.')).toBeInTheDocument();

    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
    expect(agenda.getByText('Chantiers · accès à vérifier')).toBeInTheDocument();
    expect(agenda.queryByText(/Personnel local/)).not.toBeInTheDocument();
    expect(api.getEmailAuthStatus).toHaveBeenCalledTimes(1);
    expect(api.listCalendars.mock.calls).toHaveLength(2);
    expect(api.listCalendars.mock.calls.every(([, options]) => options.createDefault === false)).toBe(true);
  });

  it('borne la reprise quand le moteur reste indisponible', async () => {
    await act(async () => { render(<ConnecteursServices ouvrirAgendas={false} />); });
    await act(async () => { await vi.advanceTimersByTimeAsync(12000); });

    expect(api.getEmailAuthStatus).toHaveBeenCalledTimes(2);
    expect(api.listCalendars).toHaveBeenCalledTimes(2);
    expect(screen.getByText('Impossible de lire les agendas enregistrés.')).toBeInTheDocument();
  });

  it('annule une lecture en cours et la reprise prévue quand Connecteurs se ferme', async () => {
    api.getEmailAuthStatus.mockImplementation(() => new Promise(() => {}));

    let fermer = () => {};
    await act(async () => { fermer = render(<ConnecteursServices ouvrirAgendas={false} />).unmount; });
    fermer();
    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });

    expect(api.getEmailAuthStatus.mock.calls[0][0]?.aborted).toBe(true);
    expect(api.listCalendars).toHaveBeenCalledTimes(1);
  });
});

describe('Connecteurs, import CalDAV depuis la fiche Agenda', () => {
  const agendaLocal = { id: 'local-fictif', summary: 'Personnel local', provider: 'local' };
  const agendaImporte = { id: 'caldav-fictif', summary: 'Chantiers', provider: 'caldav' };

  beforeEach(() => {
    api.getEmailAuthStatus.mockReset().mockResolvedValue({ connected: false, accounts: [] });
    api.listCalendars.mockReset().mockResolvedValue([agendaLocal]);
    api.setupCaldavCalendars.mockReset();
  });

  async function ouvrirLeFormulaire() {
    await act(async () => { render(<ConnecteursServices ouvrirAgendas />); });
    const agenda = within(screen.getByRole('region', { name: 'Agenda' }));
    fireEvent.change(agenda.getByLabelText('Adresse du serveur'), {
      target: { value: 'https://agenda.example.invalid' },
    });
    fireEvent.change(agenda.getByLabelText('Identifiant'), { target: { value: 'camille-fictive' } });
    fireEvent.change(agenda.getByLabelText(/Mot de passe/), {
      target: { value: 'mot-de-passe-fictif' },
    });
    return agenda;
  }

  it('relit les calendriers enregistrés après l’import et actualise la même fiche', async () => {
    const agenda = await ouvrirLeFormulaire();
    expect(agenda.getByText('Aucun agenda externe enregistré dans le profil.')).toBeInTheDocument();

    let rendreCalendriers!: (calendriers: (typeof agendaImporte)[]) => void;
    api.listCalendars.mockImplementationOnce(() => new Promise((resolve) => {
      rendreCalendriers = resolve;
    }));
    api.setupCaldavCalendars.mockResolvedValue([{ ...agendaImporte, summary: 'Nom renvoyé par l’import' }]);

    await act(async () => { fireEvent.click(agenda.getByRole('button', { name: 'Enregistrer' })); });
    expect(agenda.getByText(/1 calendrier importé/)).toBeInTheDocument();
    expect(api.listCalendars).toHaveBeenLastCalledWith(undefined, {
      createDefault: false,
      signal: expect.any(AbortSignal),
    });
    expect(api.listCalendars).toHaveBeenCalledTimes(2);
    expect(agenda.getByText('Lecture des agendas…', { exact: true })).toHaveAttribute('role', 'status');
    expect(agenda.queryByText('Aucun agenda externe enregistré dans le profil.')).not.toBeInTheDocument();

    await act(async () => { rendreCalendriers([agendaLocal, agendaImporte]); });
    expect(agenda.getByText('Chantiers · accès à vérifier')).toBeInTheDocument();
    expect(agenda.queryByText(/Personnel local|Nom renvoyé par l’import/)).not.toBeInTheDocument();
    expect(api.setupCaldavCalendars).toHaveBeenCalledTimes(1);
  });

  it.each([
    { cas: 'refusé', message: /Import refusé/, reponse: new Error('Import refusé') },
    { cas: 'vide', message: /aucun calendrier n’a été importé/, reponse: [] },
  ])('conserve le récapitulatif après un import $cas', async ({ message, reponse }) => {
    api.listCalendars.mockResolvedValue([agendaLocal, agendaImporte]);
    const agenda = await ouvrirLeFormulaire();
    if (reponse instanceof Error) {
      api.setupCaldavCalendars.mockRejectedValue(reponse);
    } else {
      api.setupCaldavCalendars.mockResolvedValue(reponse);
    }

    await act(async () => { fireEvent.click(agenda.getByRole('button', { name: 'Enregistrer' })); });
    expect(agenda.getByText(message)).toBeInTheDocument();
    expect(agenda.getByText('Chantiers · accès à vérifier')).toBeInTheDocument();
    expect(api.listCalendars).toHaveBeenCalledTimes(1);
  });
});
