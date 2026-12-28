/** 0.93 : régler un point, un rappel ou un suivi depuis la conversation et l'accueil. */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { request } from '../../services/api/core';
import type { Programmation } from '../../services/api/programmations';
import { envoiVise } from '../../lib/envoiVise';
import { useDemandeDeConnexionEmail } from '../../lib/demandeDeConnexionEmail';
import { useNavigationStore } from '../../stores/navigationStore';
import { CarteLocaleDuMessage } from './CarteLocaleDuMessage';
import { LigneDuPoint } from './LigneDuPoint';

vi.mock('../../services/api/core', async (original) => ({
  ...(await original<typeof import('../../services/api/core')>()), request: vi.fn(),
}));

const envoi = {
  account_id: 'a', compte: 'atelier@example.test', message_id: 'Sent::1', message_rfc: '<d@example.test>', objet: 'Devis',
  destinataires: ['l.garcia@example.test'], date: null, quand: 'lundi 21 décembre à 22 h',
};
let liste: Programmation[];
let branche: boolean;
const corps = (route: string) => {
  const appel = vi.mocked(request).mock.calls.find(([chemin, options]) => chemin === route && options?.body);
  return appel && JSON.parse(String(appel[1]?.body));
};
const point = (champs: Partial<Programmation> = {}): Programmation => ({
  id: 'p1', genre: 'point', texte: null, heure: '08:00', jours: '1234567', le: null, jours_en_clair: 'tous les jours',
  prochaine_en_clair: 'demain à 8 h', conversation_id: null, ...champs,
});

beforeEach(() => {
  liste = [];
  branche = true;
  vi.mocked(request).mockReset();
  vi.mocked(request).mockImplementation(async (route, options) => {
    if (route === '/api/programmations') return liste;
    if (route === '/api/programmations/point') {
      const { heure, jours } = JSON.parse(String(options?.body));
      return (liste = [point({ heure, jours })])[0];
    }
    if (route === '/api/programmations/rappels') {
      const rappel = { ...point(), id: 'r1', genre: 'rappel' as const, ...JSON.parse(String(options?.body)) };
      liste = [rappel];
      return rappel;
    }
    if (options?.method === 'DELETE') { liste = []; return { arrete: true }; }
    if (route === '/api/email/envois/recents') return { branche, envois: branche ? [envoi] : [], indisponibles: [] };
    if (route === '/api/email/suivis') return { id: 's1', echeance_en_clair: 'vendredi 25 décembre à 9 h', objet: 'Devis', destinataires: envoi.destinataires };
    throw new Error(`Route inattendue ${String(route)}`);
  });
});

describe('Le point qui revient', () => {
  it('reprend l’heure de la phrase, laisse choisir les jours, puis dit le prochain passage', async () => {
    render(<CarteLocaleDuMessage carte={{ type: 'point', heure: '07:30', jours: '1234567' }} />);
    expect(await screen.findByLabelText('Heure')).toHaveValue('07:30');
    expect(screen.getByText(/Fermée, elle prépare le point à la prochaine ouverture, une seule fois/)).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'samedi' }));
    fireEvent.click(screen.getByRole('button', { name: 'dimanche' }));
    expect(liste).toEqual([]);
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Programmer ce point' })); });
    expect(corps('/api/programmations/point')).toEqual({ heure: '07:30', jours: '12345' });
    expect(await screen.findByText('demain à 8 h')).toBeVisible();
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Arrêter' })); });
    expect(await screen.findByRole('button', { name: 'Programmer ce point' })).toBeVisible();
  });

  it('sans aucun jour choisi, rien ne peut être programmé', async () => {
    render(<CarteLocaleDuMessage carte={{ type: 'point', heure: '08:00', jours: '1' }} />);
    fireEvent.click(await screen.findByRole('button', { name: 'lundi' }));
    expect(screen.getByRole('button', { name: 'Programmer ce point' })).toBeDisabled();
  });

  it('redemandé à une autre heure, propose le changement en un clic', async () => {
    liste = [point()];
    render(<CarteLocaleDuMessage carte={{ type: 'point', heure: '09:15', jours: '12345' }} />);
    const bouton = await screen.findByRole('button', { name: 'Passer à 9 h 15, du lundi au vendredi' });
    await act(async () => { fireEvent.click(bouton); });
    expect(corps('/api/programmations/point')).toEqual({ id: 'p1', heure: '09:15', jours: '12345' });
  });

  it('se voit sur l’accueil sous le titre une fois programmé, et au pied sinon', async () => {
    const { unmount } = render(<><LigneDuPoint montrer="programme" /><LigneDuPoint montrer="propose" /></>);
    expect(await screen.findByRole('button', { name: 'Recevoir le point du matin' })).toBeVisible();
    expect(screen.getAllByTestId('ligne-du-point')).toHaveLength(1);
    unmount();
    liste = [point()];
    render(<><LigneDuPoint montrer="programme" /><LigneDuPoint montrer="propose" /></>);
    expect(await screen.findByText('Ton point arrive demain à 8 h.')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'Régler' }));
    expect(within(screen.getByRole('dialog', { name: 'Point du matin et rappels' })).getByText(/sans service d’IA/)).toBeVisible();
  });

  it('un moteur muet ne fait pas croire qu’aucun point n’est programmé', async () => {
    vi.mocked(request).mockRejectedValue(new Error('moteur arrêté'));
    render(<LigneDuPoint montrer="propose" />);
    await waitFor(() => expect(request).toHaveBeenCalled());
    expect(screen.queryByTestId('ligne-du-point')).toBeNull();
  });
});

describe('Le rappel', () => {
  it('se relit, se corrige, se programme et s’annule', async () => {
    render(<CarteLocaleDuMessage carte={{ type: 'rappel', heure: '10:00', le: '2027-01-08', texte: 'Appeler Lucie' }} />);
    fireEvent.change(await screen.findByLabelText('Me rappeler de'), { target: { value: 'Appeler Lucie Garcia' } });
    // 0.94 : le jour de la semaine se lit sous la date, et suit la correction.
    expect(screen.getByText(/vendredi 8 janvier/)).toBeInTheDocument();
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Programmer ce rappel' })); });
    expect(corps('/api/programmations/rappels')).toEqual({ texte: 'Appeler Lucie Garcia', le: '2027-01-08', heure: '10:00' });
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Annuler ce rappel' })); });
    expect(await screen.findByText('Rappel annulé.')).toBeVisible();
  });
});

describe('La réponse attendue', () => {
  it('vise le mail de la personne nommée et surveille en un clic', async () => {
    render(<CarteLocaleDuMessage carte={{ type: 'suivi', destinataire: 'Mme Garcia', echeance: '2026-12-25' }} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Me prévenir sans réponse vendredi 25 décembre' }));
    expect(await screen.findByText(/je regarde ta boîte vendredi 25 décembre à 9 h pour « Devis »/)).toBeVisible();
    expect(corps('/api/email/suivis')).toEqual({ account_id: 'a', message_id: 'Sent::1', message_rfc: '<d@example.test>', echeance: '2026-12-25' });
  });

  it('sans boîte, propose de la brancher au lieu d’échouer', async () => {
    branche = false;
    render(<CarteLocaleDuMessage carte={{ type: 'suivi', destinataire: null, echeance: null }} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Brancher mes mails' }));
    expect(useDemandeDeConnexionEmail.getState().demande).toBe('choix');
    expect(useNavigationStore.getState().activeView).toBe('email');
  });

  it('ne choisit pas un mail au hasard quand la personne est inconnue', () => {
    expect(envoiVise([envoi], 'M. Dupond')).toBeNull();
    expect(envoiVise([{ ...envoi, destinataires: ['m.martin@clients.test'] }], 'le client')).toBeNull();
    expect(envoiVise([envoi], 'Lucie García')).toBeNull();
    expect(envoiVise([envoi], 'Mme García')).toBe(envoi);
    expect(envoiVise([envoi], 'l.garcia@example.test')).toBe(envoi);
    expect(envoiVise([envoi], null)).toBe(envoi);
  });
});

describe('Retour sur la carte de suivi', () => {
  it('rattache le suivi au message qui portait le choix', async () => {
    render(<CarteLocaleDuMessage carte={{ type: 'suivi', message_id: 'carte', destinataire: 'Mme Garcia', echeance: '2026-12-25' }} />);
    fireEvent.click(await screen.findByRole('button', { name: /Me prévenir sans réponse/ }));
    await screen.findByText(/je regarde ta boîte/);
    expect(corps('/api/email/suivis').carte_message_id).toBe('carte');
  });

  it('relit la bonne échéance sans reproposer le dernier mail', async () => {
    vi.mocked(request).mockResolvedValueOnce([
      { id: 's2', statut: 'pending', objet: 'Un autre devis', destinataires: [] },
      { id: 's1', statut: 'pending', objet: 'Location', echeance_en_clair: 'mercredi à 9 h', destinataires: envoi.destinataires },
    ]);
    const carte = { type: 'suivi' as const, message_id: 'carte', suivi_id: 's1' };
    render(<CarteLocaleDuMessage carte={carte} />);
    expect(await screen.findByText(/mercredi à 9 h pour « Location »/)).toBeVisible();
    expect(vi.mocked(request).mock.calls.map(([url]) => url)).toEqual(['/api/email/suivis']);
    fireEvent.click(screen.getByRole('button', { name: 'Annuler le suivi' }));
    expect(await screen.findByText(/suivi arrêté/i)).toBeVisible();
    expect(screen.queryByText('Un autre mail')).toBeNull();
  });
});

it('un ancien suivi arrêté ne propose aucun nouvel envoi à surveiller', async () => {
  vi.mocked(request).mockResolvedValueOnce([]);
  render(<CarteLocaleDuMessage carte={{ type: 'suivi', message_id: 'carte', suivi_id: 's1' }} />);
  expect(await screen.findByText(/Ce suivi n’est plus en cours/)).toBeVisible();
  expect(screen.queryByRole('button')).toBeNull();
  expect(vi.mocked(request).mock.calls.map(([url]) => url)).toEqual(['/api/email/suivis']);
});

it('rattache le suivi au retour dans le fil en mémoire et après lecture sur disque', async () => {
  const { formatMessageFromResponse } = await import('../../hooks/useConversationSync');
  const { useChatStore } = await import('../../stores/chatStore');
  const source = { id: 'm', conversation_id: 'fil', role: 'assistant' as const, model: 'action-deterministe',
    content: 'Choisis le mail.', created_at: '2026-12-24T11:00:00Z', tokens_in: null, tokens_out: null };
  const choix = { type: 'suivi', destinataire: 'Mme Garcia', echeance: '2026-12-25' };
  const bulle = formatMessageFromResponse({ ...source, extra_data: JSON.stringify({ carte_locale: choix }) });
  expect(bulle.carteLocale).toEqual({ ...choix, message_id: 'm' });
  useChatStore.setState({ currentConversationId: 'fil', conversations: [{
    id: 'fil', messages: [{ ...bulle, id: 'locale' }], title: 'Rendez-vous', createdAt: new Date(), updatedAt: new Date(),
  }] });
  render(<CarteLocaleDuMessage carte={bulle.carteLocale!} />);
  fireEvent.click(await screen.findByRole('button', { name: /Me prévenir sans réponse/ }));
  await screen.findByText(/je regarde ta boîte/);
  const relue = formatMessageFromResponse({ ...source,
    extra_data: JSON.stringify({ carte_locale: { ...choix, suivi_id: 's1' } }),
  });
  expect(relue.carteLocale?.suivi_id).toBe('s1');
  expect(useChatStore.getState().currentConversation()?.messages[0].carteLocale).toEqual(relue.carteLocale);
});
