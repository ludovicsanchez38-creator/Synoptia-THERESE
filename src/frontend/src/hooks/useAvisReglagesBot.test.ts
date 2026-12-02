import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { lireDemandesReglagesBot } from '../services/api/reglagesBot';
import { usePanelStore } from '../stores/panelStore';
import { useStatusStore } from '../stores/statusStore';
import { useAvisReglagesBot } from './useAvisReglagesBot';

vi.mock('../services/api/reglagesBot', async (importOriginal) => ({
  ...await importOriginal<typeof import('../services/api/reglagesBot')>(), lireDemandesReglagesBot: vi.fn(),
}));

afterEach(() => {
  usePanelStore.getState().closeSettings();
  useStatusStore.setState({ notifications: [] });
  vi.restoreAllMocks();
});

it('ouvre l’accord de bureau et actualise le chat après un changement délégué', async () => {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
  vi.mocked(lireDemandesReglagesBot)
    .mockResolvedValueOnce({ demandes: ['demande-fictive'], revision_chat: null, revision_images: null })
    .mockResolvedValueOnce({ demandes: ['demande-fictive'], revision_chat: 1, revision_images: null });
  const actualiser = vi.fn();
  window.addEventListener('therese:llm-config-changed', actualiser);
  try {
    renderHook(() => useAvisReglagesBot(true));
    await waitFor(() => expect(useStatusStore.getState().notifications).toHaveLength(1));
    act(() => useStatusStore.getState().notifications[0].action?.onClick());
    expect(usePanelStore.getState().requestedSettingsTab).toBe('privacy');
    expect(usePanelStore.getState().requestedSettingsSection).toBe('reglagesBot');

    act(() => document.dispatchEvent(new Event('visibilitychange')));
    await waitFor(() => expect(actualiser).toHaveBeenCalledOnce());
    expect(useStatusStore.getState().notifications).toHaveLength(1);
  } finally {
    window.removeEventListener('therese:llm-config-changed', actualiser);
  }
});

it('signale seulement les nouvelles révisions du Studio Images', async () => {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
  const surveiller = vi.mocked(lireDemandesReglagesBot);
  surveiller.mockClear();
  surveiller
    .mockResolvedValueOnce({ demandes: [], revision_chat: null, revision_images: null })
    .mockResolvedValueOnce({ demandes: [], revision_chat: null, revision_images: 2 })
    .mockResolvedValueOnce({ demandes: [], revision_chat: null, revision_images: 2 })
    .mockResolvedValueOnce({ demandes: [], revision_chat: null, revision_images: 3 });
  const images = vi.fn();
  const chat = vi.fn();
  window.addEventListener('therese:images-config-changed', images);
  window.addEventListener('therese:llm-config-changed', chat);
  try {
    await act(async () => { renderHook(() => useAvisReglagesBot(true)); });
    expect(images).not.toHaveBeenCalled();
    await act(async () => document.dispatchEvent(new Event('visibilitychange')));
    expect(images).toHaveBeenCalledOnce();
    await act(async () => document.dispatchEvent(new Event('visibilitychange')));
    expect(images).toHaveBeenCalledOnce();
    await act(async () => document.dispatchEvent(new Event('visibilitychange')));
    expect(images).toHaveBeenCalledTimes(2);
    expect(chat).not.toHaveBeenCalled();
  } finally {
    window.removeEventListener('therese:images-config-changed', images);
    window.removeEventListener('therese:llm-config-changed', chat);
  }
});
