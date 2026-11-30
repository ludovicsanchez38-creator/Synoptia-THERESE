import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { useEmailStore } from '../../stores/emailStore';
import { EmailDetail } from './EmailDetail';

const { lister, enregistrer } = vi.hoisted(() => ({ lister: vi.fn(), enregistrer: vi.fn() }));
vi.mock('../../services/api/email', async (original) => ({
  ...await original<typeof import('../../services/api/email')>(),
  listerPiecesRecues: lister,
  enregistrerPieceRecue: enregistrer,
}));

const piece = { id: '0', filename: 'Devis été.pdf', content_type: 'application/pdf', size: 42 };

beforeEach(() => {
  vi.resetAllMocks();
  useEmailStore.setState({
    messages: [{
      id: '42', thread_id: '42', subject: 'Devis', from_email: 'essai@example.test', from_name: 'Essai',
      to_emails: [], reply_to_emails: [], date: '2026-11-30T09:00:00Z', labels: [],
      is_read: true, is_starred: false, is_draft: false, has_attachments: true,
      snippet: null, body_plain: 'Voici le devis.', body_html: null,
    }],
  });
});

it('montre le nom, le type et le poids, puis enregistre au clic', async () => {
  lister.mockResolvedValue([piece]);
  enregistrer.mockResolvedValue(true);
  render(<EmailDetail accountId="compte-1" messageId="42" />);

  expect(await screen.findByText(piece.filename)).toBeVisible();
  expect(screen.getByText(/application\/pdf.*42 o/)).toBeVisible();
  expect(enregistrer).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Enregistrer Devis été.pdf' }));
  expect(enregistrer).toHaveBeenCalledWith('compte-1', '42', piece, expect.any(AbortSignal));
  expect(await within(screen.getByRole('region', { name: 'Pièces jointes' }))
    .findByText('Enregistrement de « Devis été.pdf » lancé.')).toBeVisible();
});

it('ignore les pièces de la boîte quittée même quand les identifiants sont égaux', async () => {
  let livrer!: (pieces: typeof piece[]) => void;
  lister.mockReturnValueOnce(new Promise(resolve => { livrer = resolve; }));
  lister.mockResolvedValueOnce([{ ...piece, filename: 'Autre devis.pdf' }]);
  const vue = render(<EmailDetail accountId="compte-1" messageId="42" />);
  vue.rerender(<EmailDetail accountId="compte-2" messageId="42" />);

  expect(await screen.findByText('Autre devis.pdf')).toBeVisible();
  expect(lister.mock.calls[0][2].aborted).toBe(true);
  await act(async () => { livrer([piece]); });
  expect(screen.queryByText(piece.filename)).not.toBeInTheDocument();
});
