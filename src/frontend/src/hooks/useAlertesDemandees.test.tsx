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
