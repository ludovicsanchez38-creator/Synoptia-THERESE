import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { lireDemandesReglagesBot } from '../services/api/reglagesBot';
import { usePanelStore } from '../stores/panelStore';
import { useStatusStore } from '../stores/statusStore';
import { useAvisReglagesBot } from './useAvisReglagesBot';

vi.mock('../services/api/reglagesBot', () => ({ lireDemandesReglagesBot: vi.fn() }));

afterEach(() => {
  usePanelStore.getState().closeSettings();
  useStatusStore.setState({ notifications: [] });
  vi.restoreAllMocks();
});

it('ouvre l’accord de bureau et actualise le chat après un changement délégué', async () => {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
  vi.mocked(lireDemandesReglagesBot)
    .mockResolvedValueOnce({ demandes: ['demande-fictive'], revision_chat: null })
    .mockResolvedValueOnce({ demandes: ['demande-fictive'], revision_chat: 1 });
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
