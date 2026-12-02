import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { CapabilityCenter } from './CapabilityCenter';

const recherches = [
  ['Outlook', /^Connecter Outlook/, 'microsoft'],
  ['Microsoft 365', /^Connecter Outlook/, 'microsoft'],
  ['Outlook.com', /^Connecter Outlook/, 'microsoft'],
  ['Odoo', /^Connecter Odoo/, 'odoo'],
  ['Gmail', /^Connecter Gmail/, 'gmail'],
  ['agenda', /^Brancher un agenda/, 'agenda'],
] as const;

describe('Accès aux connexions depuis les Capacités', () => {
  it.each(recherches)('trouve %s et transmet la destination', (recherche, libelle, service) => {
    const onChoose = vi.fn();
    render(<CapabilityCenter onChoose={onChoose} onClose={vi.fn()} />);
    fireEvent.change(screen.getByRole('searchbox', { name: 'Rechercher une capacité' }), {
      target: { value: recherche },
    });
    fireEvent.click(screen.getByRole('button', { name: libelle }));
    expect(onChoose).toHaveBeenCalledWith(expect.objectContaining({ destination: { kind: 'connexion', service } }));
  });
});
