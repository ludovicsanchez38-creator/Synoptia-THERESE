/** Un point du matin et un point le vendredi, chacun se règle sur sa propre ligne. */
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { request } from '../../services/api/core';
import type { Programmation } from '../../services/api/programmations';
import { ouvrirLeFil } from '../../lib/filDuServeur';
import { demandeProgrammee } from '../../lib/demandesProgrammees';
import { LISTES_A_RELIRE } from '../../lib/listesARelire';
import { CarteLocaleDuMessage } from './CarteLocaleDuMessage';
import { LigneDuPoint } from './LigneDuPoint';

vi.mock('../../lib/filDuServeur', () => ({ ouvrirLeFil: vi.fn() }));
vi.mock('../../services/api/core', async (original) => ({
  ...(await original<typeof import('../../services/api/core')>()), request: vi.fn(),
}));

const matin: Programmation = {
  id: 'matin', genre: 'point', texte: null, le: null, conversation_id: null, jours: '1234567', heure: '07:30',
  jours_en_clair: 'tous les jours', prochaine_en_clair: 'demain à 7 h 30',
};
const soir = { ...matin, id: 'soir', jours: '5', heure: '17:00', jours_en_clair: 'le vendredi', prochaine_en_clair: 'vendredi 8 janvier à 17 h' };
const base = '/api/programmations';
let liste: Programmation[];
let gestes: unknown[];
beforeEach(() => {
  liste = [matin, soir];
  gestes = [];
  vi.mocked(request).mockReset().mockImplementation(async (route, options) => {
    if (route === base) return [...liste];
    if (route === base + '/point') {
      const valeurs = JSON.parse(String(options?.body));
      gestes.push(valeurs);
      const cible = valeurs.id ? liste.find((p) => p.id === valeurs.id) : soir;
      if (!cible) throw new Error('Choisis un point.');
      const point = { ...cible, heure: valeurs.heure, jours: valeurs.jours };
      liste = [...liste.filter((p) => p.id !== cible.id), point];
      return point;
    }
    gestes.push(route);
    if (route === base + '/point/maintenant?programmation_id=soir') return { conversation_id: 'fil-du-soir' };
    if (options?.method === 'DELETE') {
      liste = liste.filter((p) => route !== base + '/' + p.id);
      return { arrete: true };
    }
    throw new Error('Chemin inattendu');
  });
});

async function cliquer(bouton: HTMLElement) {
  await act(async () => { fireEvent.click(bouton); });
}

it('l’accueil montre les deux passages et chaque geste du vendredi épargne le matin', async () => {
  render(<LigneDuPoint montrer="programme" />);
  const ligne = await screen.findByTestId('ligne-du-point');
  expect(ligne).toHaveTextContent('demain à 7 h 30');
  expect(ligne).toHaveTextContent('vendredi 8 janvier à 17 h');
  await cliquer(screen.getByRole('button', { name: 'Régler' }));
  const vendredi = within(screen.getByRole('group', { name: 'Point le vendredi à 17 h' }));
  await cliquer(vendredi.getByRole('button', { name: 'Voir le point maintenant' }));
  expect(ouvrirLeFil).toHaveBeenCalledWith('fil-du-soir');
  await cliquer(vendredi.getByRole('button', { name: 'Changer l’heure ou les jours' }));
  const heure = vendredi.getByLabelText('Heure');
  expect(heure).toHaveValue('17:00');
  fireEvent.change(heure, { target: { value: '18:30' } });
  await cliquer(vendredi.getByRole('button', { name: 'Enregistrer' }));
  expect(gestes).toEqual([base + '/point/maintenant?programmation_id=soir', { id: 'soir', heure: '18:30', jours: '5' }]);
  const change = within(screen.getByRole('group', { name: 'Point le vendredi à 18 h 30' }));
  await cliquer(change.getByRole('button', { name: 'Arrêter' }));
  expect(gestes.at(-1)).toBe(base + '/soir');
  expect(liste).toEqual([matin]);
  expect(ligne).toHaveTextContent('Ton point arrive demain à 7 h 30.');
});

it('depuis le réglage, ajoute un vendredi sans toucher au premier point', async () => {
  liste = [matin];
  render(<LigneDuPoint montrer="programme" />);
  await cliquer(await screen.findByRole('button', { name: 'Régler' }));
  await cliquer(screen.getByRole('button', { name: 'Ajouter un point' }));
  fireEvent.change(screen.getByLabelText('Heure'), { target: { value: '17:00' } });
  for (const nom of ['lundi', 'mardi', 'mercredi', 'jeudi', 'samedi', 'dimanche']) {
    fireEvent.click(screen.getByRole('button', { name: nom }));
  }
  expect(gestes).toEqual([]);
  await cliquer(screen.getByRole('button', { name: 'Programmer ce point' }));
  expect(gestes).toEqual([{ heure: '17:00', jours: '5' }]);
  expect(liste).toEqual([matin, soir]);
  expect(screen.getByRole('group', { name: 'Point le vendredi à 17 h' })).toBeVisible();
});

it('dans le fil, la demande du vendredi offre d’abord son ajout, même avec un point actif', async () => {
  liste = [matin];
  render(<CarteLocaleDuMessage carte={{ type: 'point', heure: '17:00', jours: '5', message_id: 'carte' }} />);
  expect(await screen.findByLabelText('Heure')).toHaveValue('17:00');
  expect(screen.getByRole('button', { name: 'vendredi' })).toHaveAttribute('aria-pressed', 'true');
  expect(gestes).toEqual([]);
  await cliquer(screen.getByRole('button', { name: 'Programmer ce point' }));
  expect(gestes).toEqual([{ heure: '17:00', jours: '5', message_id: 'carte' }]);
  expect(liste).toEqual([matin, soir]);
  expect(screen.queryByRole('button', { name: 'Programmer ce point' })).toBeNull();
  expect(screen.getByRole('group', { name: 'Point le vendredi à 17 h' })).toBeVisible();
});

it('une carte déjà réglée ne repropose pas son ancien horaire après une modification', async () => {
  render(<CarteLocaleDuMessage carte={{ type: 'point', heure: '16:00', jours: '5', point_id: 'soir' }} />);
  expect(await screen.findByRole('group', { name: 'Point le vendredi à 17 h' })).toBeVisible();
  expect(screen.queryByLabelText('Heure')).toBeNull();
  expect(screen.queryByRole('button', { name: /Passer à/ })).toBeNull();
});

it('une confirmation par le modèle rafraîchit la liste déjà ouverte', async () => {
  liste = [matin];
  render(<LigneDuPoint montrer="programme" />);
  const ligne = await screen.findByTestId('ligne-du-point');
  liste = [matin, soir];
  await act(async () => { window.dispatchEvent(new CustomEvent(LISTES_A_RELIRE)); });
  expect(ligne).toHaveTextContent('vendredi 8 janvier à 17 h');
});

it('reconnaît localement un autre point sans prendre une demande de vente', () => {
  expect(demandeProgrammee('Ajoute un autre point chaque vendredi à 17 h')).toBe(true);
  expect(demandeProgrammee('Ajoute un autre point sur les ventes chaque vendredi à 17 h')).toBe(false);
});

it('si le vendredi est arrêté ailleurs pendant le réglage, le matin reste accessible', async () => {
  render(<LigneDuPoint montrer="programme" />);
  await cliquer(await screen.findByRole('button', { name: 'Régler' }));
  const vendredi = within(screen.getByRole('group', { name: 'Point le vendredi à 17 h' }));
  await cliquer(vendredi.getByRole('button', { name: 'Changer l’heure ou les jours' }));
  liste = [matin];
  await act(async () => { window.dispatchEvent(new CustomEvent(LISTES_A_RELIRE)); });
  expect(screen.queryByLabelText('Heure')).toBeNull();
  expect(screen.getByRole('button', { name: 'Ajouter un point' })).toBeVisible();
  expect(screen.getByRole('button', { name: 'Changer l’heure ou les jours' })).toBeVisible();
  expect(gestes).toEqual([]);
});

it('ajouter depuis une carte déjà réglée ne déplace pas son lien vers le point suivant', async () => {
  liste = [matin];
  render(<CarteLocaleDuMessage carte={{ type: 'point', heure: '07:30', jours: '1234567', message_id: 'carte', point_id: 'matin' }} />);
  await cliquer(await screen.findByRole('button', { name: 'Ajouter un point' }));
  fireEvent.change(screen.getByLabelText('Heure'), { target: { value: '17:00' } });
  await cliquer(screen.getByRole('button', { name: 'Programmer ce point' }));
  expect(gestes).toEqual([{ heure: '17:00', jours: '1234567' }]);
  expect(liste[0]).toEqual(matin);
});
