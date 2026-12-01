import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { useEmailStore } from '../../stores/emailStore';
import { EmailDetail } from './EmailDetail';

const { exporter } = vi.hoisted(() => ({ exporter: vi.fn() }));
vi.mock('../../services/api/email', async (original) => ({
  ...await original<typeof import('../../services/api/email')>(),
  exporterMessage: exporter,
}));

const bouton = () => screen.getByRole('button', { name: 'Exporter le message' });

beforeEach(() => {
  exporter.mockReset();
  useEmailStore.setState({
    messages: [{
      id: 'INBOX::42', thread_id: 'fil-42', subject: 'Devis', from_email: 'essai@example.test', from_name: 'Essai',
      to_emails: [], reply_to_emails: [], date: '2026-11-30T09:00:00Z', labels: [],
      is_read: true, is_starred: false, is_draft: false, has_attachments: false,
      snippet: null, body_plain: 'Voici le devis.', body_html: null,
    }],
  });
});

it('exporte depuis le lecteur, même sans pièce jointe, puis explique la réouverture', async () => {
  exporter.mockResolvedValue('enregistre');
  render(<EmailDetail accountId="compte-1" messageId="INBOX::42" />);
  expect(exporter).not.toHaveBeenCalled();
  fireEvent.click(bouton());
  expect(exporter).toHaveBeenCalledWith('compte-1', 'INBOX::42', expect.any(AbortSignal));
  expect(await screen.findByText(/Archive enregistrée.*message\.html/)).toBeVisible();
});

it('montre le refus, puis permet de réessayer sans annoncer de copie locale lors d’une annulation', async () => {
  exporter.mockRejectedValueOnce(new Error('pièce indisponible')).mockResolvedValueOnce('annule');
  render(<EmailDetail accountId="compte-1" messageId="INBOX::42" />);
  fireEvent.click(bouton());
  expect(await screen.findByRole('alert')).toHaveTextContent('Impossible d’exporter une copie complète');
  await act(async () => { fireEvent.click(bouton()); });
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(screen.queryByText(/Archive enregistrée/)).not.toBeInTheDocument();
  expect(bouton()).toBeEnabled();
});

it('annule l’export en vol si une autre boîte ouvre le même identifiant', async () => {
  let terminer!: (valeur: string) => void;
  exporter.mockReturnValue(new Promise(resolve => { terminer = resolve; }));
  const vue = render(<EmailDetail accountId="compte-1" messageId="INBOX::42" />);
  const commande = bouton();
  commande.focus();
  fireEvent.click(commande);
  expect(commande).toHaveAttribute('aria-disabled', 'true');
  expect(commande).toHaveFocus();
  fireEvent.click(commande);
  expect(exporter).toHaveBeenCalledTimes(1);
  vue.rerender(<EmailDetail accountId="compte-2" messageId="INBOX::42" />);
  expect(exporter.mock.calls[0][2].aborted).toBe(true);
  await act(async () => { terminer('enregistre'); });
  expect(bouton()).toBeEnabled();
  expect(bouton()).not.toHaveAttribute('aria-disabled');
  expect(screen.queryByText(/Archive enregistrée/)).not.toBeInTheDocument();
});
