/** 0.93 (Plateau, passe 7) : sur la carte d'un Excel de clients, chaque adresse s'écrivait deux fois, « (mailto:…) » compris. */
import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { CompactMarkdown } from './CompactMarkdown';

it('écrit une adresse une seule fois, et garde visible une destination cachée', () => {
  const { container } = render(<CompactMarkdown liensActifs={false}>{'| Client | E-mail |\n| --- | --- |\n| Ada | ada@exemple.test |'}</CompactMarkdown>);
  expect(screen.getByText('ada@exemple.test')).toBeInTheDocument();
  expect(container.textContent).not.toContain('mailto:');

  render(<CompactMarkdown liensActifs={false}>{'[Ada](mailto:autre@exemple.test)'}</CompactMarkdown>);
  expect(document.body.textContent).toContain('(mailto:autre@exemple.test)');
});
