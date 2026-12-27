import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { LISTES_A_RELIRE } from '../../lib/listesARelire';
import { confirmTool, lirePdfDuMail } from '../../services/api/chat';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import type { Invoice } from '../../services/api';
import { cellulesStatut } from '../invoices/presentationFacture';
import { ToolConfirmationCard } from './ToolConfirmationCard';

vi.mock('../../services/api/chat', () => ({
  confirmTool: vi.fn().mockResolvedValue({ status: 'executed', tool_name: 'send_email', result: 'Envoi confirmé' }),
  lirePdfDuMail: vi.fn().mockResolvedValue(new Blob(['%PDF'], { type: 'application/pdf' })),
}));

function poser(emission: boolean) {
  useToolConfirmationStore.getState().add({
    confirmation_id: 'carte', conversationId: 'fil', tool_name: 'send_email',
    arguments: {
      to: 'zoe@exemple.test', subject: 'Pose', body: 'Bonjour, voici votre facture.',
      _confirmation_destination: { account: 'atelier@exemple.test' },
      _piece_ecran: { nom: 'FACT-2026-002.pdf', client: 'Zoé Vidal', montant: '460,00 € TTC', emission, genre: 'facture' },
    },
  });
  return render(<ToolConfirmationCard />);
}

beforeEach(() => {
  vi.clearAllMocks();
  useChatStore.setState({ currentConversationId: 'fil' });
  useToolConfirmationStore.setState({ pending: [] });
});

it('montre l’émission sur la carte du mail et relit la liste après accord', async () => {
  const relire = vi.fn();
  window.addEventListener(LISTES_A_RELIRE, relire, { once: true });
  poser(true);
  for (const texte of [/FACT-2026-002.pdf/, /Zoé Vidal/, /460,00 € TTC/, /zoe@exemple.test/, /atelier@exemple.test/, /Bonjour/]) {
    expect(screen.getAllByText(texte).length).toBeGreaterThan(0);
  }
  expect(screen.getByText(/même si l’envoi échoue/i)).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Émettre et envoyer' }));
  await waitFor(() => expect(relire).toHaveBeenCalledTimes(1));
  expect(confirmTool).toHaveBeenCalledTimes(1);
});

it('permet de relire la pièce déjà émise sans envoyer ni réémettre', async () => {
  const creer = vi.fn(() => 'blob:exemple');
  const liberer = vi.fn();
  vi.stubGlobal('URL', class extends URL { static createObjectURL = creer; static revokeObjectURL = liberer; });
  try {
    const { unmount } = poser(false);
    expect(screen.getByRole('button', { name: 'Envoyer' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Voir le PDF/ }));
    await waitFor(() => expect(screen.getByTitle('FACT-2026-002.pdf')).toBeTruthy());
    expect(lirePdfDuMail).toHaveBeenCalledWith('fil', 'carte');
    expect(confirmTool).not.toHaveBeenCalled();
    unmount();
    expect(liberer).toHaveBeenCalledWith('blob:exemple');
  } finally {
    vi.unstubAllGlobals();
  }
});


it('relit le texte du même PDF quand le poste ne possède pas de lecteur intégré', async () => {
  vi.mocked(lirePdfDuMail).mockResolvedValueOnce({
    type: 'text/plain', text: async () => 'Une ligne de la facture',
  } as Blob);
  poser(true);
  fireEvent.click(screen.getByRole('button', { name: /Voir le PDF/ }));
  expect(await screen.findByText('Une ligne de la facture')).toBeTruthy();
  expect(confirmTool).not.toHaveBeenCalled();
});

it.each(['devis', 'facture'] as const)('%s sans reçu du fournisseur, la colonne Envoi le précise', (document_type) => {
  const piece = {
    document_type, status: 'sent', sent_at: null, envoi_non_confirme: true,
    issue_date: '2026-12-27T00:00:00Z', due_date: '2027-01-26T00:00:00Z',
  } as Invoice;
  const { envoi } = cellulesStatut(piece);
  expect(envoi.texte).toBe('Envoi non confirmé');
  expect(envoi.sous).toBe(document_type === 'devis' ? 'Émis le 27/12/2026' : 'Émise le 27/12/2026');
});

it('rafraîchit aussi la liste quand le nouvel essai obtient enfin le reçu', async () => {
  const relire = vi.fn();
  window.addEventListener(LISTES_A_RELIRE, relire, { once: true });
  poser(false);
  fireEvent.click(screen.getByRole('button', { name: 'Envoyer' }));
  await waitFor(() => expect(relire).toHaveBeenCalledTimes(1));
});
