import { act, renderHook } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { alertesAMontrer, markNotificationRead, type AppNotification } from '../services/api/notifications';
import { useEmailStore } from '../stores/emailStore';
import { useNavigationStore } from '../stores/navigationStore';
import { useStatusStore } from '../stores/statusStore';
import { ouvrirDepuisLAlerte, useAlertesDemandees } from './useAlertesDemandees';

vi.mock('../services/api/notifications', () => ({ alertesAMontrer: vi.fn(), markNotificationRead: vi.fn() }));

const alerte: AppNotification = {
  id: 'a1', title: 'Pas de réponse à ton mail', message: 'client@example.test n’a pas répondu.', type: 'reminder',
  source: 'suivi_reponse', action_url: '/email/suivis/s-1', action_label: 'Voir le suivi', is_read: false,
  created_at: '', read_at: null,
};

beforeEach(() => {
  vi.resetAllMocks();
  useStatusStore.setState({ notifications: [] });
  vi.mocked(markNotificationRead).mockResolvedValue(alerte);
});

it('montre l’alerte une seule fois et mène au suivi', async () => {
  vi.mocked(alertesAMontrer).mockResolvedValue([alerte]);
  renderHook(() => useAlertesDemandees(true));
  await act(async () => { await Promise.resolve(); });
  await act(async () => { document.dispatchEvent(new Event('visibilitychange')); await Promise.resolve(); });
  const [montree, ...autres] = useStatusStore.getState().notifications;
  expect(autres).toEqual([]);
  expect(montree).toMatchObject({ title: alerte.title, duration: 0 });
  expect(markNotificationRead).toHaveBeenCalledWith('a1');
  montree.action?.onClick();
  expect(useEmailStore.getState()).toMatchObject({ enAttenteDemandee: true, suiviDemande: 's-1' });
  expect(useNavigationStore.getState().activeView).toBe('email');
});

it('une adresse inconnue ne propose aucun bouton', () => {
  expect(ouvrirDepuisLAlerte({ action_url: 'https://exemple.test' })).toBeNull();
  expect(ouvrirDepuisLAlerte({ action_url: null })).toBeNull();
});

it.each([false, true])('le rappel tardif attend le retour de la fenêtre masquée pendant la lecture (autre alerte avant : %s)', async (avant) => {
  const visibilite = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
  const rappel: AppNotification = {
    ...alerte, id: 'pain', title: 'Rappel', source: 'rappel', action_url: null, action_label: null,
    message: 'Le pain (Prévu à 8 h 05, repris à 10 h 25.)',
  };
  try {
    vi.mocked(alertesAMontrer).mockResolvedValueOnce(avant ? [alerte, rappel] : [rappel])
      .mockResolvedValueOnce([rappel]).mockResolvedValue([]);
    if (avant) {
      vi.mocked(markNotificationRead).mockImplementationOnce(async () => {
        visibilite.mockReturnValue('hidden');
        return alerte;
      });
    }
    renderHook(() => useAlertesDemandees(true));
    if (!avant) visibilite.mockReturnValue('hidden');
    await act(async () => {});
    expect(alertesAMontrer).toHaveBeenCalledOnce();
    expect(markNotificationRead).not.toHaveBeenCalledWith('pain');
    expect(useStatusStore.getState().notifications).toHaveLength(avant ? 1 : 0);

    visibilite.mockReturnValue('visible');
    await act(async () => { document.dispatchEvent(new Event('visibilitychange')); });
    await act(async () => { document.dispatchEvent(new Event('visibilitychange')); });
    expect(useStatusStore.getState().notifications.filter(n => n.message === rappel.message)).toHaveLength(1);
    expect(vi.mocked(markNotificationRead).mock.calls.filter(([id]) => id === 'pain')).toHaveLength(1);
  } finally {
    visibilite.mockRestore();
  }
});
