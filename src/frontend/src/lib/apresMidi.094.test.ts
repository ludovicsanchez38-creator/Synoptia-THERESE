import { expect, it } from 'vitest';
import { demandeLocale } from './premiersGestes';

it.each([
  "Rappelle-moi demain à 3 h de l’après-midi le rendez-vous de Zoé",
  "Peux-tu me rappeler aujourd'hui à 14:15 de l'après-midi, merci",
  "Rappelle-moi à 3 h de l'après-midi demain le rendez-vous de Zoé",
])("ne promet pas une lecture locale si la note ne se lit pas après le moment (%s)", (phrase) => {
  expect(demandeLocale(phrase)).toBe(false);
});

it.each([
  "Rappelle-moi demain à 3 h de l'après-midi d'appeler Zoé",
  "Rappelle-moi à 3 h de l’après-midi demain de sortir la benne",
  "Rappelle-moi demain à 3 h de préparer le devis",
])("la note complète reste sur le poste (%s)", (phrase) => {
  expect(demandeLocale(phrase)).toBe(true);
});
