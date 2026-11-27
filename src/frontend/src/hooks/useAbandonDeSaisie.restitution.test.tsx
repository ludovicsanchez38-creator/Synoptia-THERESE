import { renderHook } from '@testing-library/react';
import { expect, it, vi } from 'vitest';

import { useAbandonDeSaisie } from './useAbandonDeSaisie';

it('rend le focus au déclencheur quand le document reste actif', () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  const declencheur = document.createElement('button');
  document.body.append(declencheur);
  try {
    declencheur.focus();
    const { unmount } = renderHook(() => useAbandonDeSaisie({
      modifie: false,
      abandonner: vi.fn(),
    }));
    declencheur.blur();
    unmount();
    expect(document.activeElement).toBe(document.body);
    vi.runOnlyPendingTimers();
    expect(document.activeElement).toBe(declencheur);
  } finally {
    declencheur.remove();
    vi.useRealTimers();
  }
});

it('termine la restitution de focus si le document a disparu', () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  try {
    const { unmount } = renderHook(() => useAbandonDeSaisie({
      modifie: false,
      abandonner: vi.fn(),
    }));
    unmount();
    expect(vi.getTimerCount()).toBeGreaterThan(0);
    vi.stubGlobal('document', undefined);
    expect(() => vi.runOnlyPendingTimers()).not.toThrow();
  } finally {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});
