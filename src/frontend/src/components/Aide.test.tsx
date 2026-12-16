import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { open } from '@tauri-apps/plugin-shell';
import { Aide } from './Aide';
import { LIEN_SECURITE } from './onboarding/SecurityStep';

beforeEach(() => vi.clearAllMocks());

it('ouvre le guide embarqué et la page sécurité depuis l’aide', () => {
  render(<Aide />);
  fireEvent.click(screen.getByRole('button', { name: 'Aide' }));
  fireEvent.click(screen.getByRole('button', { name: 'Ouvrir le guide' }));

  const guide = screen.getByRole('article', { name: 'Guide des testeurs' });
  expect(within(guide).getByRole('heading', { name: 'Guide des testeurs de THÉRÈSE' })).toBeVisible();
  expect(within(guide).getByText(/les PDF de devis et de factures peuvent échouer/)).toBeVisible();
  expect(guide).toHaveTextContent(
    "À la connexion, OpenAI vérifie si ton compte et ton espace de travail permettent d'utiliser ton forfait dans THÉRÈSE.",
  );
  expect(guide).not.toHaveTextContent(/Go, Plus, Pro et Business/);
  const joindre = within(guide).getByText('Joindre des fichiers', { exact: true });
  expect(joindre).toBeVisible();
  expect(joindre.closest('p')).toHaveTextContent('25 Mo');
  expect(within(guide).queryByText(/est masquée dans le composeur/)).not.toBeInTheDocument();
  expect(within(guide).getByRole('link', { name: 'Politique de confidentialité de Synthetic' }))
    .toHaveAttribute('href', 'https://synthetic.new/policies/privacy');
  // 0.90.2 : cinq captures gardées de la 0.90.1, six nouvelles (dont À propos refaite).
  expect(within(guide).getAllByRole('img')).toHaveLength(11);
  expect(open).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole('link', { name: 'Lire la page sécurité' }));
  expect(open).toHaveBeenCalledWith(LIEN_SECURITE);
});

it('ferme et rouvre le guide sans dépendre d’un lecteur externe', () => {
  render(<Aide />);
  fireEvent.click(screen.getByRole('button', { name: 'Aide' }));
  fireEvent.click(screen.getByRole('button', { name: 'Ouvrir le guide' }));
  fireEvent.click(screen.getByRole('button', { name: 'Masquer le guide' }));
  expect(screen.queryByRole('article', { name: 'Guide des testeurs' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Ouvrir le guide' }));
  expect(screen.getByRole('article', { name: 'Guide des testeurs' })).toBeVisible();
  expect(open).not.toHaveBeenCalled();
});
