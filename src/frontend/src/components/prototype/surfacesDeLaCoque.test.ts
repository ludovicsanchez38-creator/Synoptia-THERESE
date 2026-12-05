import { describe, expect, it } from 'vitest';
import {
  basculerAgrandi,
  etatInitial,
  fermerLaPage,
  fermerLesOutils,
  fermerLeVolet,
  fermerLOutil,
  ouvrirLaConversation,
  ouvrirLeParcours,
  ouvrirLeVolet,
  ouvrirUnePage,
  ouvrirUnOutil,
  rangerPourLAccueil,
  retourParLeStore,
  type EtatDesSurfaces,
} from './surfacesDeLaCoque';

const accueil: EtatDesSurfaces = etatInitial(false);

describe('surfaces de la coque : une seule chose à droite', () => {
  it('ouvrir un outil remplace le parcours, et inversement', () => {
    const parcours = ouvrirLeParcours(accueil);
    const outil = ouvrirUnOutil(parcours, 'calculator');
    expect(outil.droite).toEqual({ type: 'outil', outil: 'calculator' });
    expect(ouvrirLeParcours(outil).droite).toEqual({ type: 'parcours' });
  });

  it('le volet remplace un outil, et un outil remplace le volet', () => {
    const volet = ouvrirLeVolet(ouvrirUnOutil(accueil, 'images'), 'email');
    expect(volet.droite).toEqual({ type: 'volet', vue: 'email' });
    expect(ouvrirUnOutil(volet, 'voice').droite).toEqual({ type: 'outil', outil: 'voice' });
  });

  it('fermer un outil qui n’est pas ouvert ne touche à rien', () => {
    const parcours = ouvrirLeParcours(accueil);
    expect(fermerLOutil(parcours, 'images')).toBe(parcours);
    expect(fermerLesOutils(parcours)).toBe(parcours);
  });
});

describe('surfaces de la coque : la conversation (entrée 9)', () => {
  it('garde le parcours à côté quand la fenêtre le permet', () => {
    const etat = ouvrirLaConversation(ouvrirLeParcours(accueil), true);
    expect(etat.colonne).toEqual({ type: 'conversation' });
    expect(etat.droite).toEqual({ type: 'parcours' });
  });

  it('ferme le parcours sous le seuil, où il recouvrirait la conversation', () => {
    expect(ouvrirLaConversation(ouvrirLeParcours(accueil), false).droite).toBeNull();
  });

  it('referme un outil ; le volet reste à côté, et cède la place sous le seuil', () => {
    expect(ouvrirLaConversation(ouvrirUnOutil(accueil, 'calculator'), false).droite).toBeNull();
    expect(ouvrirLaConversation(ouvrirLeVolet(accueil, 'files'), true).droite).toEqual({ type: 'volet', vue: 'files' });
    expect(ouvrirLaConversation(ouvrirLeVolet(accueil, 'files'), false).droite).toBeNull();
  });

  it('quitte le mode agrandi : la conversation doit se voir', () => {
    expect(ouvrirLaConversation(basculerAgrandi(ouvrirLeVolet(accueil, 'crm')), true).agrandi).toBe(false);
  });
});

describe('surfaces de la coque : les pages', () => {
  it('une page ferme parcours et outils (0.89) mais garde le volet', () => {
    expect(ouvrirUnePage(ouvrirUnOutil(accueil, 'images'), 'tasks').droite).toBeNull();
    expect(ouvrirUnePage(ouvrirLeVolet(accueil, 'email'), 'tasks').droite).toEqual({ type: 'volet', vue: 'email' });
    expect(ouvrirUnePage(ouvrirLeVolet(accueil, 'email'), 'tasks', false).droite).toBeNull();
    expect(ouvrirUnePage(basculerAgrandi(ouvrirLeVolet(accueil, 'email')), 'tasks').agrandi).toBe(false);
  });

  it('fermer la page rend l’accueil', () => {
    expect(fermerLaPage(ouvrirUnePage(accueil, 'tasks')).colonne).toEqual({ type: 'accueil' });
  });

  it('un outil ouvert reste quand le store revient à l’accueil (relance depuis l’Agenda)', () => {
    const etat = ouvrirUnOutil(ouvrirUnePage(accueil, 'calendar'), 'follow-ups');
    expect(retourParLeStore(etat)).toEqual({ colonne: { type: 'accueil' }, droite: { type: 'outil', outil: 'follow-ups' }, agrandi: false });
  });

  it('« Accueil » range tout', () => {
    const etat = basculerAgrandi(ouvrirLeVolet(ouvrirUnePage(accueil, 'tasks'), 'crm'));
    expect(rangerPourLAccueil(etat)).toEqual(accueil);
  });
});

describe('surfaces de la coque : agrandir', () => {
  it('n’agrandit rien quand la droite est vide, et se perd à la fermeture', () => {
    expect(basculerAgrandi(accueil)).toBe(accueil);
    const agrandi = basculerAgrandi(ouvrirLeVolet(accueil, 'crm'));
    expect(agrandi.agrandi).toBe(true);
    expect(fermerLeVolet(agrandi).agrandi).toBe(false);
  });

  it('rouvrir la même vue garde le mode ; changer de vue le quitte', () => {
    const agrandi = basculerAgrandi(ouvrirLeVolet(accueil, 'crm'));
    expect(ouvrirLeVolet(agrandi, 'crm').agrandi).toBe(true);
    expect(ouvrirLeVolet(agrandi, 'email').agrandi).toBe(false);
  });
});
