import { fireEvent, render, screen } from '@testing-library/react';
import { Scanner } from '@tailwindcss/oxide';
import { transform } from 'lightningcss';
import { compile } from 'tailwindcss';
import { expect, it, vi } from 'vitest';

vi.mock('./components/onboarding', () => ({ OnboardingWizard: () => null }));
vi.mock('./components/prototype/ConversationCanvasPrototype', () => ({
  ConversationCanvasPrototype: () => <main id="main-content" />,
}));
vi.mock('./components/actions', () => ({ ActionPanel: () => null }));
vi.mock('./components/app/CommonToolConfirmationLayer', () => ({ CommonToolConfirmationLayer: () => null }));
vi.mock('./components/app/ExternalActionConfirmation', () => ({
  PrototypeExternalActionConfirmationProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));
vi.mock('./components/ui/Notifications', () => ({ Notifications: () => null }));
vi.mock('./components/ui/FournisseurMiseAJour', async () => {
  const { useState } = await import('react');
  const { ContexteMiseAJourNative } = await import('./hooks/useMiseAJourNative');
  type Phase = 'available' | 'preparing';
  return {
    FournisseurMiseAJour: function FournisseurMiseAJour({ children }: { children: React.ReactNode }) {
      const [phase, setPhase] = useState<Phase>('available');
      return (
        <ContexteMiseAJourNative.Provider value={{
          state: phase === 'available' ? { phase, version: '0.89.0' } : { phase },
          verifier: vi.fn().mockResolvedValue(false),
          installer: async () => setPhase('preparing'),
          redemarrer: vi.fn(),
        }}>
          {children}
        </ContexteMiseAJourNative.Provider>
      );
    },
  };
});
vi.mock('./components/ui/SidecarStatusBanner', () => ({
  SidecarStatusBanner: () => <button type="button">Relancer le moteur</button>,
}));
vi.mock('./hooks/useHealthCheck', () => ({ useHealthCheck: vi.fn() }));
vi.mock('./lib/capacites/generation', () => ({ controlerGenerationAuDemarrage: vi.fn().mockResolvedValue(undefined) }));
vi.mock('./lib/profileStorageIsolation', () => ({ isolateDataProfilePersistence: vi.fn(() => 'unchanged') }));
vi.mock('./lib/consentSync', () => ({ synchroniserConsentements: vi.fn().mockResolvedValue(undefined) }));
vi.mock('./services/api', async (importOriginal) => ({
  ...await importOriginal<typeof import('./services/api')>(),
  initializeAuth: vi.fn().mockResolvedValue(undefined),
  getStats: vi.fn().mockResolvedValue({ data_dir: '/profils/test' }),
  getOnboardingStatus: vi.fn().mockResolvedValue({ completed: true }),
}));

import App from './App';

it('place le lien d’évitement avant les actions des bandeaux dans l’ordre du clavier', async () => {
  render(<App />);
  const lien = await screen.findByRole('link', { name: 'Aller au contenu principal' });
  const actions = [
    screen.getByRole('button', { name: 'Installer maintenant' }),
    screen.getByRole('button', { name: 'Relancer le moteur' }),
  ];

  for (const action of actions) {
    expect(lien.compareDocumentPosition(action)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  }
});

it('rend le focus au lien d’évitement après la fermeture du bandeau au clavier', async () => {
  render(<App />);
  const fermer = await screen.findByRole('button', { name: 'Fermer le bandeau de mise à jour' });
  fermer.focus();
  fireEvent.click(fermer, { detail: 0 });

  expect(screen.queryByTestId('update-banner')).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Aller au contenu principal' })).toHaveFocus();
});

it('laisse le lien d’évitement masqué après une fermeture à la souris', async () => {
  render(<App />);
  const fermer = await screen.findByRole('button', { name: 'Fermer le bandeau de mise à jour' });
  fireEvent.click(fermer, { detail: 1 });

  expect(screen.queryByTestId('update-banner')).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Aller au contenu principal' })).not.toHaveFocus();
});

it.each([
  [0, true],
  [1, false],
])('gère le focus quand l’installation retire le bouton (compteur de clics %i)', async (detail, avecRelais) => {
  render(<App />);
  const installer = await screen.findByRole('button', { name: 'Installer maintenant' });
  const statut = screen.getByTestId('update-banner');
  installer.focus();
  fireEvent.click(installer, { detail });

  expect(installer).not.toBeInTheDocument();
  expect(statut).toHaveTextContent('Préparation de la mise à jour');
  expect(document.activeElement === statut).toBe(avecRelais);
});

it('B-1915 : le lien focalisé est au-dessus du chrome avec le CSS produit par Tailwind', async () => {
  render(<App />);
  const lien = await screen.findByRole('link', { name: 'Aller au contenu principal' });
  const scanner = new Scanner({ sources: [{ base: process.cwd(), pattern: 'src/**/*.{ts,tsx}', negated: false }] });
  const classesProduites = new Set(scanner.scan());
  const classesDuLien = [...lien.classList].filter((classe) => classe.includes('z-') && classesProduites.has(classe));
  const tailwind = await compile('@tailwind utilities;');
  const css = tailwind.build(classesDuLien);
  const style = document.createElement('style');
  style.textContent = transform({ filename: 'test.css', code: Buffer.from(css), targets: { chrome: 90 << 16 } }).code.toString();
  document.head.append(style);
  try {
    lien.focus();
    expect(lien).toHaveFocus();
    expect(Number(getComputedStyle(lien).zIndex)).toBeGreaterThanOrEqual(50);
    expect(lien).toHaveAttribute('href', '#main-content');
  } finally {
    style.remove();
  }
});
