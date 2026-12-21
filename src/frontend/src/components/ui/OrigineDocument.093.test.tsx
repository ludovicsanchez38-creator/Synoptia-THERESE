import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

const origineDeLaFiche = vi.hoisted(() => vi.fn());
vi.mock('../../services/api/origines', () => ({ origineDeLaFiche }));

import { nommerLesDocuments } from '../../lib/nommerLesDocuments';
import { OrigineDocument } from './OrigineDocument';

beforeEach(() => origineDeLaFiche.mockReset());

it('dit l’origine d’une fiche tirée d’un document', async () => {
  origineDeLaFiche.mockResolvedValue({ documents: ['notes.md'] });
  render(<OrigineDocument genre="contact" id="c-1" />);
  await waitFor(() => expect(screen.getByText(/Informations tirées de « notes.md »\. .*accord « documents »/)).toBeTruthy());
  expect(origineDeLaFiche).toHaveBeenCalledWith('contact', 'c-1');
});

it('se tait pour une fiche ordinaire, une lecture impossible ou une création', async () => {
  origineDeLaFiche.mockResolvedValueOnce({ documents: [] }).mockRejectedValueOnce(new Error('panne'));
  const { container, rerender } = render(<OrigineDocument genre="contact" id="c-1" />);
  rerender(<OrigineDocument genre="contact" id="c-2" />);
  rerender(<OrigineDocument genre="contact" id={undefined} />);
  await waitFor(() => expect(origineDeLaFiche).toHaveBeenCalledTimes(2));
  expect(container.textContent).toBe('');
});

it('nomme les documents sans allonger la phrase', () => {
  expect(nommerLesDocuments(['a', 'b'])).toBe('« a » et « b »');
  expect(nommerLesDocuments(['a', 'b', 'c', 'd'])).toBe('« a », « b » et 2 autres documents');
  expect(nommerLesDocuments(undefined)).toBe('un document');
});
