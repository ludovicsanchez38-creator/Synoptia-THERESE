import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useStatusStore } from '../../stores/statusStore';
import { MessageBubble } from './MessageBubble';

const contenu = 'Voici le calcul de Karim.\n\n```text\n25000 * 0.017\n```';

afterEach(() => {
  vi.unstubAllGlobals();
  useStatusStore.setState({ notifications: [] });
});

it.each([
  ['Copier le message', contenu],
  ['Copier', '25000 * 0.017'],
])('signale un refus du presse-papiers puis laisse réessayer avec « %s »', async (nom, attendu) => {
  const writeText = vi.fn()
    .mockRejectedValueOnce(new DOMException('Refus du système', 'NotAllowedError'))
    .mockResolvedValueOnce(undefined);
  vi.stubGlobal('navigator', Object.create(navigator, { clipboard: { value: { writeText } } }));
  render(<MessageBubble message={{ id: 'm', role: 'assistant', content: contenu, timestamp: new Date() }} />);
  const bouton = screen.getByRole('button', { name: nom });
  bouton.focus();
  fireEvent.click(bouton);
  await waitFor(() => expect(useStatusStore.getState().notifications).toMatchObject([
    { type: 'error', title: 'Copie impossible', message: expect.stringContaining('presse-papiers') },
  ]));
  expect(bouton).toHaveFocus();
  expect(screen.queryByText('Copié')).not.toBeInTheDocument();
  useStatusStore.getState().addNotification({ type: 'info', title: 'Document enregistré', duration: 0 });
  fireEvent.click(bouton);
  await waitFor(() => expect(writeText).toHaveBeenCalledTimes(2));
  expect(writeText).toHaveBeenNthCalledWith(1, attendu);
  expect(writeText).toHaveBeenNthCalledWith(2, attendu);
  expect(useStatusStore.getState().notifications).toHaveLength(1);
  expect(useStatusStore.getState().notifications[0].title).toBe('Document enregistré');
  if (nom === 'Copier') await waitFor(() => expect(screen.getByText('Copié')).toBeVisible());
});

it('ignore le refus tardif de la première tentative quand la seconde a réussi', async () => {
  let refuser!: (raison: Error) => void;
  const attente = new Promise<void>((_, rejet) => { refuser = rejet; });
  const writeText = vi.fn().mockReturnValueOnce(attente).mockResolvedValueOnce(undefined);
  vi.stubGlobal('navigator', Object.create(navigator, { clipboard: { value: { writeText } } }));
  render(<MessageBubble message={{ id: 'm', role: 'assistant', content: contenu, timestamp: new Date() }} />);
  const bouton = screen.getByRole('button', { name: 'Copier' });
  fireEvent.click(bouton);
  fireEvent.click(bouton);
  await waitFor(() => expect(screen.getByText('Copié')).toBeVisible());
  await act(async () => refuser(new Error('Refus tardif')));
  expect(screen.getByText('Copié')).toBeVisible();
  expect(useStatusStore.getState().notifications).toHaveLength(0);
});
