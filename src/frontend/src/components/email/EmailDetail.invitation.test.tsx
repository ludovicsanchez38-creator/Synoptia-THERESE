import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { useEmailStore } from '../../stores/emailStore';
import { EmailDetail } from './EmailDetail';

const { lister, lire, apercu, importer, agendas } = vi.hoisted(() => ({
  lister: vi.fn(), lire: vi.fn(), apercu: vi.fn(), importer: vi.fn(), agendas: vi.fn(),
}));
vi.mock('../../services/api/email', async (original) => ({
  ...await original<typeof import('../../services/api/email')>(),
  listerPiecesRecues: lister,
  lirePieceRecue: lire,
}));
vi.mock('../../services/api/calendar', async (original) => ({
  ...await original<typeof import('../../services/api/calendar')>(),
  apercuInvitationICS: apercu,
  importerInvitationICS: importer,
  listCalendars: agendas,
}));

const invitation = { id: 'pièce-2', filename: 'Invitation.ICS', content_type: 'application/octet-stream', size: 301 };
const calendrier = { summary: 'Revue de devis', location: 'Atelier', start: '2026-12-02T10:00:00',
  end: '2026-12-02T10:45:00', all_day: false, recurring: false };

beforeEach(() => {
  vi.resetAllMocks();
  useEmailStore.setState({
    messages: [{
      id: '42', thread_id: '42', subject: 'Un rendez-vous', from_email: 'essai@example.test', from_name: 'Essai',
      to_emails: [], reply_to_emails: [], date: '2026-11-30T09:00:00Z', labels: [],
      is_read: true, is_starred: false, is_draft: false, has_attachments: true,
      snippet: null, body_plain: 'Voici l’invitation.', body_html: null,
    }],
  });
  lister.mockResolvedValue([invitation]);
  lire.mockResolvedValue(new Blob(['invitation']));
  apercu.mockResolvedValue(calendrier);
  agendas.mockResolvedValue([{ id: 'perso', summary: 'Personnel' }, { id: 'terrain', summary: 'Terrain' }]);
});

it('n’écrit qu’après avoir affiché le rendez-vous et obtenu la confirmation', async () => {
  importer.mockResolvedValue({ imported: 1, skipped: 0, calendar_name: 'Terrain' });
  render(<EmailDetail accountId="compte-1" messageId="42" />);
  const ouvrir = await screen.findByRole('button', { name: 'Voir l’invitation' });
  const annonce = ouvrir.parentElement?.querySelector('[aria-live="polite"]');
  expect(annonce).toHaveAttribute('aria-atomic', 'true');
  expect(annonce).toBeEmptyDOMElement();
  expect(lire).not.toHaveBeenCalled();
  fireEvent.click(ouvrir);
  const dialogue = within(await screen.findByRole('dialog', { name: 'Invitation à un rendez-vous' }));
  expect(await dialogue.findByText('Revue de devis')).toBeVisible();
  expect(dialogue.getByText('Atelier')).toBeVisible();
  expect(dialogue.getByText(/10:45/)).toBeVisible();
  expect(lire).toHaveBeenCalledWith('compte-1', '42', invitation, expect.any(AbortSignal));
  expect(agendas).toHaveBeenCalledWith(undefined, { createDefault: false, provider: 'local' });
  expect(importer).not.toHaveBeenCalled();

  fireEvent.click(dialogue.getByRole('button', { name: 'Annuler' }));
  expect(importer).not.toHaveBeenCalled();
  fireEvent.click(ouvrir);
  const confirmation = within(await screen.findByRole('dialog', { name: 'Invitation à un rendez-vous' }));
  const selection = await confirmation.findByRole('combobox', { name: 'Agenda local' });
  fireEvent.change(selection, { target: { value: 'terrain' } });
  const ajouter = confirmation.getByRole('button', { name: 'Ajouter à l’agenda' });
  fireEvent.click(ajouter);
  fireEvent.click(ajouter);
  expect(importer).toHaveBeenCalledExactlyOnceWith(apercu.mock.calls[1][0], 'terrain');
  expect(await screen.findByText('Rendez-vous ajouté à « Terrain ».')).toBeVisible();
  expect(annonce).toHaveTextContent('Rendez-vous ajouté à « Terrain ».');
});

it('abandonne un aperçu de la boîte quittée', async () => {
  let livrer!: (valeur: typeof calendrier) => void;
  apercu.mockImplementationOnce(() => new Promise(resolve => { livrer = resolve; }));
  lister.mockResolvedValueOnce([invitation]).mockResolvedValueOnce([]);
  const vue = render(<EmailDetail accountId="compte-1" messageId="42" />);
  fireEvent.click(await screen.findByRole('button', { name: 'Voir l’invitation' }));
  await screen.findByText('Lecture de l’invitation…');
  await vi.waitFor(() => expect(apercu).toHaveBeenCalledTimes(1));
  vue.rerender(<EmailDetail accountId="compte-2" messageId="42" />);
  livrer(calendrier);
  expect(await screen.findByText('Aucune pièce jointe disponible.')).toBeVisible();
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(apercu.mock.calls[0][1].aborted).toBe(true);
  expect(importer).not.toHaveBeenCalled();
});
