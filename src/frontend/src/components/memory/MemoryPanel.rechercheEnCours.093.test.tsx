/** 0.93 (Plateau, passe 7) : « Aucun contact ne correspond à « Véronique Turrel » », affiché pendant que la recherche courait encore. */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { useContactsStore } from '../../stores/contactsStore';
import { MemoryPanel } from './MemoryPanel';

vi.mock('../../services/api', async (original) => ({
  ...(await original<typeof import('../../services/api')>()),
  listContactsWithScope: vi.fn().mockResolvedValue([]),
}));

let finir: () => void = () => undefined;

beforeEach(() => {
  useContactsStore.setState({
    contacts: [],
    searchResults: null,
    truncated: true,
    error: null,
    fetchContacts: vi.fn().mockResolvedValue(undefined),
    search: vi.fn(
      (q: string) =>
        new Promise<void>((resolve) => {
          if (!q.trim()) {
            resolve();
            return;
          }
          finir = () => {
            useContactsStore.setState({ searchResults: [] });
            resolve();
          };
        }),
    ),
  });
});

it('n’annonce aucun contact absent avant la fin de la recherche', async () => {
  render(<MemoryPanel standalone />);
  fireEvent.change(await screen.findByTestId('memory-search-input'), { target: { value: 'Véronique' } });
  await waitFor(() => expect(useContactsStore.getState().search).toHaveBeenCalledWith('Véronique'), { timeout: 3000 });
  expect(screen.queryByText(/Aucun contact ne correspond/)).not.toBeInTheDocument();
  finir();
  expect(await screen.findByText(/Aucun contact ne correspond à « Véronique »/)).toBeInTheDocument();
});
