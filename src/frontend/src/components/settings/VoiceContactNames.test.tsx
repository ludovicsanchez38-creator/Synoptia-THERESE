import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { getVoiceContactNames } from '../../services/api/voice';
import { useDemoStore } from '../../stores/demoStore';
import { VoiceContactNames } from './VoiceContactNames';

vi.mock('../../services/api/voice', () => ({ getVoiceContactNames: vi.fn() }));

const titre = 'Noms de contacts utilisés par Turbo';

afterEach(() => {
  vi.resetAllMocks();
  act(() => useDemoStore.setState({ enabled: false }));
});

it('ne demande aucun nom en démo et referme la liste quand le masque revient', async () => {
  useDemoStore.setState({ enabled: true });
  vi.mocked(getVoiceContactNames).mockResolvedValue(['Lina Exemple']);
  render(<VoiceContactNames />);
  expect(screen.queryByText(titre)).toBeNull();
  expect(getVoiceContactNames).not.toHaveBeenCalled();
  act(() => useDemoStore.setState({ enabled: false }));
  fireEvent.click(screen.getByText(titre));
  expect(await screen.findByText('Lina Exemple')).toBeVisible();
  act(() => useDemoStore.setState({ enabled: true }));
  expect(screen.queryByText('Lina Exemple')).toBeNull();
  act(() => useDemoStore.setState({ enabled: false }));
  expect(screen.getByText(titre).closest('details')).not.toHaveAttribute('open');
  expect(screen.queryByText('Lina Exemple')).toBeNull();
});

it('interrompt aussi la lecture en cours au passage en démo', async () => {
  vi.mocked(getVoiceContactNames).mockReturnValue(new Promise(() => {}));
  render(<VoiceContactNames />);
  fireEvent.click(screen.getByText(titre));
  await waitFor(() => expect(getVoiceContactNames).toHaveBeenCalledTimes(1));
  const [signal] = vi.mocked(getVoiceContactNames).mock.calls[0];
  act(() => useDemoStore.setState({ enabled: true }));
  expect(signal?.aborted).toBe(true);
});
