import { expect, it } from 'vitest';
import { demandeLocale } from './premiersGestes';

it.each([
  'Rappelle-moi à 3 h de l’après-midi appeler Karim',
  "Tu peux me rappeler demain à 3 h de l'après-midi, merci",
  'Rappelle-moi à 3 h demain de l’après-midi le rendez-vous de Zoé',
])('ne confond pas le moment avec le début de la note dans « %s »', (message) => {
  expect(demandeLocale(message)).toBe(false);
});

it.each([
  'Rappelle-moi à 3 h de l’après-midi',
  'Rappelle-moi demain à 3 h de l’après-midi d’appeler Karim',
  "Tu peux me rappeler à 3 h de l'après-midi demain de sortir la benne",
  'Rappelle-moi à 3 h demain de l’après-midi que Zoé passe',
  'Rappelle-moi à 3 h de lire le planning de l’après-midi',
])('garde le rappel reconnu sur le poste dans « %s »', (message) => {
  expect(demandeLocale(message)).toBe(true);
});
