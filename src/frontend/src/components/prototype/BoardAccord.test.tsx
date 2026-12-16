import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { BoardRequest, PreparationDebat } from '../../services/api/board';
import { AccordDebat } from './AccordDebat';
import { categoriesDebat } from './filDebat';
import { ouverture } from './exempleDebat.testUtils';

const demande: BoardRequest = { question: ouverture.sujet, context: 'Quatre inscrits', mode: ouverture.mode };
const carte: PreparationDebat = { ...ouverture, empreinte: 'empreinte-exemple', categories: [...categoriesDebat] };

it('nomme les six destinataires, prévient du tarif inconnu et attend un nouveau clic à chaque débat', () => {
  const confirmer = vi.fn();
  const annuler = vi.fn();
  const afficher = () => render(<AccordDebat demande={demande} carte={carte} confirmer={confirmer} annuler={annuler} />);
  const premiere = afficher();
  const bloc = screen.getByRole('group', { name: /Confirmer le débat/ });
  const liste = within(bloc).getAllByRole('listitem');
  expect(liste).toHaveLength(6);
  carte.participants.forEach((p, i) => {
    expect(liste[i]).toHaveTextContent(p.personnage);
    expect(liste[i]).toHaveTextContent(p.modele);
    expect(liste[i].textContent?.toLowerCase()).toContain(p.fournisseur);
  });
  expect(liste[5]).toHaveTextContent('tarif inconnu');
  expect(bloc).toHaveTextContent(/plafonds.*jour.*mois/);
  expect(bloc).toHaveTextContent('Quatre inscrits');
  expect(bloc).toHaveTextContent('25 appels au plus');
  expect(bloc).toHaveTextContent(/secondes chances comprises/);
  expect(bloc).toHaveTextContent(/recherche web.*avant le tour de table/i);
  for (const categorie of ['question', 'contexte utile', 'profil local utile', 'résultats web',
    'avis des autres conseillers', 'interventions du dirigeant']) expect(bloc).toHaveTextContent(categorie);
  expect(screen.getByRole('button', { name: 'Annuler' })).toHaveFocus();
  fireEvent.click(screen.getByRole('button', { name: 'Annuler' }));
  expect(annuler).toHaveBeenCalledOnce();
  expect(confirmer).not.toHaveBeenCalled();
  premiere.unmount();
  for (let n = 0; n < 2; n++) {
    const vue = afficher();
    expect(confirmer).toHaveBeenCalledTimes(n);
    fireEvent.click(screen.getByRole('button', { name: 'Confirmer et lancer' }));
    expect(confirmer).toHaveBeenCalledTimes(n + 1);
    vue.unmount();
  }
});

it('confirme le format local à onze appels sans autorisation Cloud', () => {
  const locale: PreparationDebat = { ...carte, mode: 'sovereign', recherche_web: false,
    appels_max: 11, categories: [], participants: carte.participants.map(p => ({ ...p, fournisseur: 'ollama', modele: 'local' })) };
  render(<AccordDebat demande={{ ...demande, mode: 'sovereign' }} carte={locale} confirmer={vi.fn()} annuler={vi.fn()} />);
  const bloc = screen.getByRole('group');
  expect(bloc).toHaveTextContent('11 appels au plus');
  expect(bloc).toHaveTextContent('local, sans coût');
  expect(bloc).not.toHaveTextContent(/tarif inconnu|25 appels|crédits|résultats web|accord Cloud/);
  expect(within(bloc).getAllByRole('listitem')).toHaveLength(6);
});

it('ne propose aucun lancement si le destinataire ou les catégories ne correspondent plus', () => {
  const confirmer = vi.fn();
  for (const invalide of [
    { ...carte, categories: carte.categories.slice(0, 4) },
    { ...carte, categories: [...carte.categories, 'autre donnée'] },
    { ...carte, participants: carte.participants.slice(1) },
    { ...carte, participants: [...carte.participants.slice(1), carte.participants[1]] },
    { ...carte, mode: 'sovereign' as const },
  ]) {
    const vue = render(<AccordDebat demande={demande} carte={invalide} confirmer={confirmer} annuler={vi.fn()} />);
    expect(screen.getByRole('alert')).toHaveTextContent(/prépar/i);
    expect(screen.queryByRole('button', { name: 'Confirmer et lancer' })).toBeNull();
    vue.unmount();
  }
  expect(confirmer).not.toHaveBeenCalled();
});

it.each([
  ['un fournisseur différent', { ...demande, fournisseurs: { analyst: 'mistral' } }, carte],
  ['un autre modèle du même service', { ...demande, modeles: { analyst: 'gpt-6.2-sol' } }, carte],
  ['l’abonnement réservé au chat', demande, { ...carte, participants: carte.participants.map(
    p => p.id === 'therese' ? { ...p, fournisseur: 'chatgpt' } : p) }],
  ['des destinataires Cloud annoncés comme locaux', { ...demande, mode: 'sovereign' as const }, {
    ...carte, mode: 'sovereign' as const, categories: [], appels_max: 11 as const, recherche_web: false,
  }],
  ['Ollama Cloud à la place du modèle local de Thérèse', { ...demande, mode: 'sovereign' }, {
    ...carte, mode: 'sovereign', categories: [], appels_max: 11, recherche_web: false,
    participants: carte.participants.map(p => ({ ...p, fournisseur: 'ollama', modele: p.id === 'therese' ? 'test:cloud' : 'local' })),
  }],
  ['un autre modèle local', { ...demande, mode: 'sovereign' as const, ollama_models: { analyst: 'petit' } }, {
    ...carte, mode: 'sovereign' as const, categories: [], appels_max: 11 as const, recherche_web: false,
    participants: carte.participants.map(p => ({ ...p, fournisseur: 'ollama', modele: 'grand' })),
  }],
] satisfies [string, BoardRequest, PreparationDebat][])('empêche de confirmer %s', (_, choix, reponse) => {
  render(<AccordDebat demande={choix} carte={reponse} confirmer={vi.fn()} annuler={vi.fn()} />);
  expect(screen.queryByRole('button', { name: 'Confirmer et lancer' })).toBeNull();
  expect(screen.getByRole('alert')).toHaveTextContent(/destinataires/);
  expect(screen.getByRole('button', { name: 'Annuler' })).toHaveFocus();
});

it.each([
  [3, '3.00 $'], [0.05, '0.05 $'], [0.001, '0.001 $'], [0.120001, '0.120001 $'], [1e-7, '0.0000001 $'],
] as const)('présente le plafond exact de %s dollar avant de demander l’accord', (plafond, texte) => {
  render(<AccordDebat demande={demande} carte={{ ...carte, plafond_usd: plafond }} confirmer={vi.fn()} annuler={vi.fn()} />);
  expect(screen.getByRole('group')).toHaveTextContent('Plafond de ' + texte);
});

it.each([
  ['jour', 0.02, 'Il reste 0.02 $ sur le plafond du jour.'],
  ['mois', 0.001, 'Il reste 0.001 $ sur le plafond du mois.'],
  ['jour_mois', 0, 'Plafonds du jour et du mois atteints.'],
  ['jour_mois', 0.02, 'Il reste 0.02 $ sur les plafonds du jour et du mois.'],
  ['jour', 0, 'Plafond du jour atteint.'],
] as const)('nomme le plafond du %s sur la carte Cloud avant tout accord', (periode, reste_usd, texte) => {
  const reponse = { ...carte, plafond_usd: 3, plafond_proche: { periode, reste_usd } };
  const confirmer = vi.fn();
  render(<AccordDebat demande={demande} carte={reponse} confirmer={confirmer} annuler={vi.fn()} />);
  expect(screen.getByRole('group')).toHaveTextContent('Plafond de 3.00 $');
  expect(screen.getByRole('group')).toHaveTextContent(texte);
  expect(confirmer).not.toHaveBeenCalled();
});
