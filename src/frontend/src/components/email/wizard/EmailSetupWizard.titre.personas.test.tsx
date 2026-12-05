/**
 * Détail de la carte des personas (05/12) : plus de « Configuration Email ».
 * Le titre visible et le nom du dialogue suivent le bouton ; par défaut,
 * « Brancher mes mails », le bouton de l'accueil.
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

vi.mock('../../../services/api', async () => {
  const reel = await vi.importActual<typeof import('../../../services/api')>('../../../services/api');
  return { ...reel, getEmailSetupStatus: vi.fn().mockResolvedValue({ google_credentials: null }) };
});

import { EmailSetupWizard } from './EmailSetupWizard';

describe('le titre de l’assistant de connexion', () => {
  it('par défaut, « Brancher mes mails », titre et nom du dialogue', async () => {
    render(<EmailSetupWizard onComplete={() => {}} onCancel={() => {}} />);
    expect(await screen.findByRole('dialog', { name: 'Brancher mes mails' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Brancher mes mails' })).toBeInTheDocument();
    expect(screen.queryByText('Configuration Email')).toBeNull();
  });

  it('le nom du bouton qui l’a ouvert', async () => {
    render(<EmailSetupWizard onComplete={() => {}} onCancel={() => {}} titre="Connecter Gmail" />);
    expect(await screen.findByRole('dialog', { name: 'Connecter Gmail' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Connecter Gmail' })).toBeInTheDocument();
  });
});
