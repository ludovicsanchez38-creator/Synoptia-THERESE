import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { EmailMessageCanvas } from './EmailConversationCard';

it('n-B-078 : le brouillon depuis l’établi reçoit aussi la consigne', async () => {
  const onGenerateDraft = vi.fn().mockResolvedValue('Jeudi à 14 h convient.');
  render(
    <EmailMessageCanvas
      resource={{ status: 'ready', error: null, data: {
        id: 'mail-pompe', thread_id: 'fil-1', account_id: 'service',
        subject: 'Contrôle de la pompe', from_name: 'Client fictif', from_email: 'client@example.test',
        to_emails: [], date: '2026-11-30T08:00:00Z', is_read: true, is_starred: false,
        is_draft: false, has_attachments: false,
        labels: [], snippet: 'Quel horaire convient ?', body_plain: 'Quel horaire convient ?',
        body_html: null, priority: null, priority_score: null,
      } }}
      onRetry={vi.fn()}
      onGenerateDraft={onGenerateDraft}
      onSaveDraft={vi.fn()}
      onOpenClassic={vi.fn()}
    />,
  );

  fireEvent.change(screen.getByRole('textbox', { name: 'Ce que je veux répondre' }), {
    target: { value: '  Proposer jeudi à 14 h  ' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Générer une proposition' }));
  expect(onGenerateDraft).toHaveBeenCalledExactlyOnceWith('mail-pompe', 'formal', 'medium', 'Proposer jeudi à 14 h');
  await waitFor(() => expect(screen.getByRole('textbox', { name: 'Corps du brouillon' })).toHaveValue('Jeudi à 14 h convient.'));
});
