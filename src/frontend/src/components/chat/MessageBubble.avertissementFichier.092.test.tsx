/**
 * 0.92 (POUR-SYN-excel, point 2) : un fichier créé par le skill auto-exécuté
 * n'a pas de reçu ; son avertissement (graphiques absents, formules sur du
 * vide) s'affiche sur la carte du fichier. Quand le message le dit déjà (reçu
 * de la carte, réponse sous accord de tâche), il n'est pas répété.
 */
import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { MessageBubble } from './MessageBubble';

const AVIS = '119 formules sur 123 ne lisent que des cellules vides (colonne « Cours » : 2 valeurs sur 64 lignes).';
const FICHIER = {
  skill_id: 'xlsx-pro', file_id: 'f1', file_name: 'fictiva.xlsx', file_size: 4917, format: 'xlsx',
  avertissement: AVIS,
};

it('la carte du fichier dit ce que le contrôle a constaté', () => {
  render(<MessageBubble message={{
    id: 'm1', role: 'assistant', timestamp: new Date(), content: 'Voici le classeur.', skillFiles: [FICHIER],
  }} />);
  expect(screen.getByTestId('avertissement-fichier')).toHaveTextContent(`À savoir : ${AVIS}`);
});

it('pas de répétition quand le message porte déjà l’avertissement', () => {
  render(<MessageBubble message={{
    id: 'm1', role: 'assistant', timestamp: new Date(), content: `Voici le classeur.\n\nÀ savoir : ${AVIS}`,
    skillFiles: [FICHIER],
  }} />);
  expect(screen.queryByTestId('avertissement-fichier')).toBeNull();
});

it('sans avertissement, la carte reste celle d’avant', () => {
  render(<MessageBubble message={{
    id: 'm1', role: 'assistant', timestamp: new Date(), content: 'Voici.',
    skillFiles: [{ ...FICHIER, avertissement: null }],
  }} />);
  expect(screen.queryByTestId('avertissement-fichier')).toBeNull();
});
