import { describe, expect, it } from 'vitest';
import { demandeLocale } from './premiersGestes';

describe('Retrouver les réglages sans demander de transmettre la question', () => {
  it.each([
    'Fais une sauvegarde',
    "Où je retire l'accord que j'ai donné à Mistral ?",
    "Qu'est-ce que tu as fait pour moi aujourd'hui ?",
    "Fais une sauvegarde de tout.",
    "Comment je fais une sauvegarde ?",
    "Comment sauvegarder mes données ?",
    "Peux-tu lancer une sauvegarde complète ?",
    "Où je retire l’accord donné à Mistral ?",
    "Comment révoquer mon consentement à Mistral ?",
    "Où annuler l'accord donné à Mistral ?",
    "Comment puis-je retirer mon accord à Mistral ?",
    "Où je vois ce que tu as fait cette semaine ?",
    "Tu as fait quoi hier ?",
    "Qu’as-tu fait cette semaine ?",
    "Qu’est-ce que tu as fait pour moi cette semaine ?",
  ])('réserve la question entière au poste pour « %s »', question => {
    expect(demandeLocale(question)).toBe(true);
  });

  it.each([
    'Fais une sauvegarde du tableau puis envoie-la à Jeanne.',
    'Crée une tâche pour retirer mon accord à Mistral.',
    'Qu’est-ce que tu as fait cette semaine pour le dossier Robin ?',
    'Réécris « Fais une sauvegarde » en italien.',
    'Fais une sauvegarde et prépare la facture.',
  ])('conserve les outils pour « %s »', question => {
    expect(demandeLocale(question)).toBe(false);
  });
});
