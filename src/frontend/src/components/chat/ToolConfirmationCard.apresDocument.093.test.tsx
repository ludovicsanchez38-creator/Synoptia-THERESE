/** 0.93 (décision du 17/12) : la carte d'une écriture tirée d'un document se valide champ par champ. */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

const confirmTool = vi.hoisted(() => vi.fn());
vi.mock('../../services/api/chat', async (original) => ({
  ...(await original<typeof import('../../services/api/chat')>()), confirmTool,
}));

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { CONSIGNE_DES_CHAMPS, ToolConfirmationCard } from './ToolConfirmationCard';

const FIL = 'fil-document';
const DEVIS = {
  contact_id: 'c-1', _contact_ecran: 'Paul Ferrier', document_type: 'devis',
  lines: [
    { description: 'Pose de cloison', quantity: 2, unit_price_ht: 1800, tva_rate: 10 },
    { description: 'Peinture', quantity: 30, unit_price_ht: 21, tva_rate: 10 },
  ],
  _champs_a_valider: ['contact_id', 'document_type', 'lines.0', 'lines.1'],
  _documents_d_origine: ['notes-visite.md'],
};

beforeEach(() => {
  confirmTool.mockReset().mockResolvedValue({ status: 'executed', result: 'Brouillon de devis créé.' });
  useChatStore.setState({ currentConversationId: FIL });
  useToolConfirmationStore.setState({ pending: [], enCours: {} });
});

function poser(args: Record<string, unknown>, outil = 'create_invoice') {
  useToolConfirmationStore.getState().add({ confirmation_id: 'k', tool_name: outil, arguments: args, conversationId: FIL });
  render(<ToolConfirmationCard />);
}

it('chaque ligne a sa case, et Confirmer attend la dernière', async () => {
  poser(DEVIS);
  const carte = screen.getByTestId('tool-confirmation');
  expect(within(carte).getByText(`Informations tirées de « notes-visite.md ». ${CONSIGNE_DES_CHAMPS}`)).toBeTruthy();
  const cases = within(carte).getAllByRole('checkbox');
  expect(cases).toHaveLength(4);
  expect(screen.getByRole('checkbox', { name: /Client :\s*Paul Ferrier/ })).toBeTruthy();
  expect(screen.getByRole('checkbox', { name: /Ligne 2 :\s*Peinture : 30 × 21,00/ })).toBeTruthy();
  const confirmer = screen.getByRole('button', { name: 'Confirmer' });
  cases.slice(0, 3).forEach((c) => fireEvent.click(c));
  expect((confirmer as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText('Il reste une ligne à cocher.')).toBeTruthy();
  fireEvent.click(cases[3]);
  fireEvent.click(confirmer);
  await waitFor(() => expect(confirmTool).toHaveBeenCalledWith('k', true, {
    conversation_id: FIL, dossier_choisi: undefined, champs_valides: DEVIS._champs_a_valider,
  }));
});

it('annuler reste possible sans rien cocher', async () => {
  poser(DEVIS);
  fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
  await waitFor(() => expect(confirmTool).toHaveBeenCalledWith('k', false, { conversation_id: FIL, dossier_choisi: undefined }));
});

it('un champ sans libellé connu se lit quand même', () => {
  poser({ summary: 'Visite', all_day: true, champ_nouveau: 'à voir',
    _champs_a_valider: ['summary', 'all_day', 'champ_nouveau'] }, 'create_calendar_event');
  expect(screen.getByRole('checkbox', { name: /Événement :\s*Visite/ })).toBeTruthy();
  expect(screen.getByRole('checkbox', { name: /Toute la journée :\s*oui/ })).toBeTruthy();
  expect(screen.getByRole('checkbox', { name: /champ_nouveau :\s*à voir/ })).toBeTruthy();
});

it('sans document, la carte reste celle d’avant', () => {
  const { _champs_a_valider: _, ...ordinaire } = DEVIS;
  poser(ordinaire);
  expect(screen.queryByRole('checkbox')).toBeNull();
  expect((screen.getByRole('button', { name: 'Confirmer' }) as HTMLButtonElement).disabled).toBe(false);
});

it('un seul total pour l’ensemble du devis, en plus des deux montants à relire', () => {
  poser(DEVIS);
  const totaux = screen.getAllByTestId('carte-total');
  expect(totaux).toHaveLength(1);
  expect(totaux[0]).toHaveTextContent('Total : 4 653,00 € TTC (4 230,00 € HT + 423,00 € de TVA)');
  expect(totaux[0].closest('label')).toBeNull();
  expect(screen.getByRole('checkbox', { name: /Ligne 1 .*Sous-total : 3\s960,00\s€ TTC/ })).toBeTruthy();
  expect(screen.getByRole('checkbox', { name: /Ligne 2 .*Sous-total : 693,00\s€ TTC/ })).toBeTruthy();
  expect(screen.getAllByRole('checkbox')).toHaveLength(4);
});

it('une seule ligne à relire ne répète pas la somme', () => {
  poser({ ...DEVIS, lines: DEVIS.lines.slice(0, 1), _champs_a_valider: DEVIS._champs_a_valider.slice(0, 3) });
  expect(screen.getByTestId('carte-total')).toHaveTextContent('Total : 3 960,00 € TTC');
  expect(screen.getByTestId('carte-total').closest('label')).toBeNull();
  expect(screen.queryByText(/Sous-total/)).toBeNull();
});

it('le total du document à deux taux additionne les lignes arrondies', () => {
  poser({ ...DEVIS, document_type: 'facture', lines: [
    { description: 'Verres', quantity: 3, unit_price_ht: 1.125, tva_rate: 20 },
    { description: 'Buffet', quantity: 3, unit_price_ht: 24, tva_rate: 10 },
  ] });
  expect(screen.getByTestId('carte-total')).toHaveTextContent('Total : 83,26 € TTC (75,38 € HT + 7,88 € de TVA)');
});

it('le devis à vérifier sans TVA reste sans taxe', () => {
  poser({ ...DEVIS, tva_applicable: false });
  expect(screen.getByTestId('carte-total')).toHaveTextContent(/^Total : 4 230,00 €$/);
  expect(screen.getByTestId('tool-confirmation')).not.toHaveTextContent('TVA');
});
