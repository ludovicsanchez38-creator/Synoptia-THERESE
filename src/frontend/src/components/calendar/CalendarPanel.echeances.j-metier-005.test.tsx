import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useCalendarStore } from '../../stores/calendarStore';
import { useEmailStore } from '../../stores/emailStore';
import { CalendarPanel } from './CalendarPanel';

const { lire } = vi.hoisted(() => ({ lire: vi.fn() }));

vi.mock('../../services/api/calendarEcheances', () => ({ lireLesEcheancesAgenda: lire }));

vi.mock('../../services/api', async () => {
  const api = await vi.importActual<typeof import('../../services/api')>('../../services/api');
  return {
    ...api,
    getEmailAuthStatus: vi.fn().mockResolvedValue({ accounts: [] }),
    listCalendars: vi.fn().mockResolvedValue([
      { id: 'local', summary: 'Mon agenda', provider: 'local' },
    ]),
    listEvents: vi.fn().mockResolvedValue([]),
  };
});

const echeances = [
  { type: 'tache', id: 'pression', jour: '2026-12-01', titre: 'Mesurer la pression', terminee: false },
  { type: 'relance-email', id: 'devis', jour: '2026-12-01', titre: 'Devis atelier', terminee: true },
  { type: 'relance-contact', id: 'louis', jour: '2026-12-01', titre: 'Louis Terrain', terminee: false },
];

const bouton = () => screen.getByRole('button', { name: 'Échéances et relances' });
const tache = { name: 'Échéance : Mesurer la pression' };

function ouvrir() {
  const onOuvrirOrigine = vi.fn();
  const options = { onOuvrirOrigine };
  render(<CalendarPanel standalone {...options} />);
  return onOuvrirOrigine;
}

describe('Calque des échéances et relances', () => {
  beforeEach(() => {
    vi.mocked(localStorage.setItem).mockClear();
    useCalendarStore.setState({
      ...useCalendarStore.getInitialState(),
      selectedDate: new Date(2026, 11, 1),
    });
    useEmailStore.setState({ accounts: [], currentAccountId: null, needsReauth: false });
    lire.mockReset().mockResolvedValue(echeances);
  });

  it('est désactivé par défaut et conserve le choix d’affichage', async () => {
    ouvrir();
    expect(bouton()).toHaveAttribute('aria-pressed', 'false');
    expect(lire).not.toHaveBeenCalled();
    fireEvent.click(bouton());
    await screen.findByRole('button', tache);
    expect(lire).toHaveBeenLastCalledWith('2026-11-30', '2027-01-11');
    const ecriture = vi.mocked(localStorage.setItem).mock.calls
      .filter(([cle]) => cle === 'calendar-storage').at(-1)?.[1];
    expect(JSON.parse(ecriture ?? 'null')).toMatchObject({ state: { afficherLesEcheances: true } });
    fireEvent.click(bouton());
    expect(screen.queryByRole('button', tache)).not.toBeInTheDocument();
    expect(useCalendarStore.getState().events).toEqual([]);
  });

  it('affiche les entrées dans les quatre vues et ouvre exactement leur origine', async () => {
    const ouvrirOrigine = ouvrir();
    fireEvent.click(bouton());
    for (const [vue, debut, fin] of [
      ['Semaine', '2026-11-30', '2026-12-07'],
      ['Jour', '2026-12-01', '2026-12-02'],
      ['Liste', '2026-12-01', '2027-01-01'],
      ['Mois', '2026-11-30', '2027-01-11'],
    ]) {
      fireEvent.click(screen.getByRole('button', { name: vue }));
      await screen.findByRole('button', tache);
      expect(lire).toHaveBeenLastCalledWith(debut, fin);
    }
    fireEvent.click(screen.getByRole('button', tache));
    expect(ouvrirOrigine).toHaveBeenLastCalledWith('tache', 'pression');
    expect(useCalendarStore.getState().currentEventId).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Relance e-mail terminée : Devis atelier' }));
    expect(ouvrirOrigine).toHaveBeenLastCalledWith('relance-email', 'devis');
    fireEvent.click(screen.getByRole('button', { name: /autre échéance ou relance/ }));
    fireEvent.click(await screen.findByRole('button', { name: 'Relance de fiche : Louis Terrain' }));
    expect(ouvrirOrigine).toHaveBeenLastCalledWith('relance-contact', 'louis');
  });

  it('ignore une ancienne réponse et garde la grille lorsque le calque échoue', async () => {
    let terminerLaLecture: (valeur: typeof echeances) => void = () => {};
    lire
      .mockImplementationOnce(() => new Promise((resolve) => { terminerLaLecture = resolve; }))
      .mockRejectedValueOnce(new Error('Lecture indisponible'))
      .mockResolvedValueOnce([]);
    ouvrir();
    fireEvent.click(bouton());
    fireEvent.click(screen.getByRole('button', { name: 'Période suivante' }));
    expect(await screen.findByText('Échéances et relances indisponibles.')).toBeInTheDocument();
    await act(async () => terminerLaLecture(echeances));
    expect(screen.queryByRole('button', tache)).not.toBeInTheDocument();
    expect(screen.getByText('lun.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Réessayer les échéances et relances' }));
    await waitFor(() => expect(screen.queryByText('Échéances et relances indisponibles.')).not.toBeInTheDocument());
    expect(lire).toHaveBeenCalledTimes(3);
  });
});
