/** 0.93 (décision de Ludo du 22/12) : « certaines options avancées peuvent manquer » seulement si c'est vrai. */
import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';

vi.mock('../../services/api/skills', () => ({ downloadSkillFile: vi.fn() }));

import { MessageBubble } from './MessageBubble';

const monter = (fichier: Record<string, unknown>) => render(<MessageBubble message={{
  id: 'm1', role: 'assistant', content: 'Voici ton document.', timestamp: new Date(),
  skillFiles: [{ skill_id: 'docx-pro', file_id: 'f1', file_name: 'devis.docx', file_size: 4000, format: 'docx', gabarit_standard: true, ...fichier }],
}} />);
const PHRASE = /créé avec une mise en page standard/i;

it('rien ne manque : le fichier se présente sans réserve', () => {
  monter({ rien_ne_manque: true });
  expect(screen.getByText('devis.docx')).toBeInTheDocument();
  expect(screen.queryByText(PHRASE)).toBeNull();
});

it('quelque chose manque : la phrase reste, avec ce qui manque', () => {
  monter({ rien_ne_manque: false, avertissement: 'le graphique demandé n’a pas pu être posé.' });
  expect(screen.getByText(PHRASE)).toBeInTheDocument();
  expect(screen.getByTestId('avertissement-fichier')).toHaveTextContent('le graphique demandé');
});

it('la réserve parle déjà de la mise en page : elle ne se dit pas deux fois', () => {
  monter({ avertissement: 'La mise en page sur mesure n’a pas abouti : THÉRÈSE a utilisé sa mise en page standard.' });
  expect(screen.queryByText(PHRASE)).toBeNull();
  expect(screen.getByTestId('avertissement-fichier')).toBeInTheDocument();
});
