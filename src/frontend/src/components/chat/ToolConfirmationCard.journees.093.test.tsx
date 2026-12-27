/** 0.93 : des congés du 26 au 3 se lisent en jours sur la carte, pas de minuit à minuit. */
import { render } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

const options = Intl.DateTimeFormat().resolvedOptions();

function poste(timeZone: string) {
  vi.spyOn(Intl.DateTimeFormat.prototype, 'resolvedOptions').mockReturnValue({ ...options, timeZone });
}

beforeEach(() => poste('Europe/Paris'));
afterEach(() => { vi.restoreAllMocks(); });

function carte(start: string, end: string, plus: Record<string, unknown> = {}) {
  useChatStore.setState({ currentConversationId: 'fil' });
  useToolConfirmationStore.setState({ pending: [] });
  useToolConfirmationStore.getState().add({
    confirmation_id: 'c', conversationId: 'fil', tool_name: 'create_calendar_event', arguments: { summary: 'Congés', start, end, ...plus },
  });
  return render(<ToolConfirmationCard />).container;
}

it('de minuit à minuit, la carte nomme le premier et le dernier jour', () => {
  const rendu = carte('2026-12-25T23:00:00Z', '2027-01-03T23:00:00Z');
  expect(rendu).toHaveTextContent('Journée entière : du samedi 26 décembre 2026 au dimanche 3 janvier 2027');
  expect(rendu).not.toHaveTextContent('00:00');
});

it('une seule journée, même en été', () => {
  expect(carte('2027-07-13T22:00:00Z', '2027-07-14T22:00:00Z')).toHaveTextContent('Journée entière : mercredi 14 juillet 2027');
});

it('un rendez-vous garde ses heures', () => {
  const rendu = carte('2027-01-12T16:00:00Z', '2027-01-12T17:00:00Z');
  expect(rendu).toHaveTextContent('17:00');
  expect(rendu).not.toHaveTextContent('Journée entière');
});

it('tirée d’un document, la carte à cocher nomme aussi le dernier jour compris', () => {
  const rendu = carte('2027-01-03T23:00:00Z', '2027-01-08T23:00:00Z', {
    _champs_a_valider: ['summary', 'start', 'end'], _documents_d_origine: ['planning.docx'], _provenance_documents: 'documents',
  });
  expect(rendu).toHaveTextContent('Début : lundi 4 janvier 2027');
  expect(rendu).toHaveTextContent('Fin : vendredi 8 janvier 2027');
  expect(rendu).not.toHaveTextContent('00:00');
});

it.each([false, true])('à La Réunion, la carte montre les deux heures du poste, après document %s', (document) => {
  poste('Indian/Reunion');
  const rendu = carte('2027-01-14T06:00:00Z', '2027-01-14T07:00:00Z', document ? {
    _champs_a_valider: ['summary', 'start', 'end'], _documents_d_origine: ['visite.docx'], _provenance_documents: 'documents',
  } : {});
  expect(rendu).toHaveTextContent('Début : jeudi 14 janvier 2027 à 10:00');
  expect(rendu).toHaveTextContent('Fin : jeudi 14 janvier 2027 à 11:00');
  if (!document) expect(rendu).toHaveTextContent('Fuseau : Indian/Reunion');
});

it('à Nouméa, une journée entière se lit le même jour que dans l’agenda', () => {
  poste('Pacific/Noumea');
  const rendu = carte('2027-01-13T13:00:00Z', '2027-01-14T13:00:00Z');
  expect(rendu).toHaveTextContent('Journée entière : jeudi 14 janvier 2027');
  expect(rendu).not.toHaveTextContent('14:00');
});

it.each([false, true])('j-courrier-010, agenda par défaut visible avant accord, après document %s', (document) => {
  const rendu = carte('2027-01-14T09:00:00Z', '2027-01-14T10:00:00Z', {
    _confirmation_destination: { calendar_name: 'Équipe', provider: 'local', par_defaut: true },
    ...(document ? { _champs_a_valider: ['summary', 'start', 'end'], _documents_d_origine: ['visite.docx'] } : {}),
  });
  expect(rendu).toHaveTextContent('Agenda par défaut : Équipe');
  expect(rendu).toHaveTextContent('Fournisseur : Local');
});

it('j-courrier-010, Outlook et son compte ne sont pas un agenda local', () => {
  const rendu = carte('2027-01-14T09:00:00Z', '2027-01-14T10:00:00Z', {
    _confirmation_destination: { calendar_name: 'Équipe', provider: 'microsoft', account: 'atelier@exemple.test' },
  });
  expect(rendu).toHaveTextContent('Calendrier : Équipe');
  expect(rendu).toHaveTextContent('Fournisseur : Outlook');
  expect(rendu).toHaveTextContent('Compte : atelier@exemple.test');
});
