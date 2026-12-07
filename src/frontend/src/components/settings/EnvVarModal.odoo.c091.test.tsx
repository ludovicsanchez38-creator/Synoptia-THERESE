/**
 * 0.91, point 17 quater (Hydro Group) : brancher Odoo sans ligne de commande.
 * Le mail du 07/12 promet : « il suffira d'y renseigner l'adresse de votre
 * Odoo, le nom de la base et une clé API ». La fenêtre des réglages demande
 * ces trois choses avec des mots de dirigeant ; seule la clé est masquée.
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { EnvVarModal } from './EnvVarModal';

const odoo = {
  id: 'odoo',
  name: 'Odoo',
  description: 'Ton ERP Odoo',
  env_required: ['ODOO_URL', 'ODOO_DB', 'ODOO_API_KEY'],
  risk_level: 'high',
  risk_warning: 'Peut lire et modifier les données de ton Odoo.',
};

function ouvrir() {
  const onSubmit = vi.fn();
  render(<EnvVarModal preset={odoo} onSubmit={onSubmit} onCancel={vi.fn()} />);
  return {
    onSubmit,
    adresse: screen.getByLabelText('Valeur de Adresse de ton Odoo') as HTMLInputElement,
    base: screen.getByLabelText('Valeur de Nom de la base') as HTMLInputElement,
    cle: screen.getByLabelText('Valeur de Clé API Odoo') as HTMLInputElement,
    installer: screen.getByRole('button', { name: 'Installer' }),
  };
}

describe('0.91 : la fenêtre de réglage d’Odoo', () => {
  it('demande l’adresse, la base et la clé, et seule la clé est masquée', () => {
    const { adresse, base, cle } = ouvrir();
    expect(screen.getByText('Adresse de ton Odoo')).toBeInTheDocument();
    expect(screen.getByText('Nom de la base')).toBeInTheDocument();
    expect(screen.getByText('Clé API Odoo')).toBeInTheDocument();
    expect(adresse.type).toBe('text');
    expect(base.type).toBe('text');
    expect(cle.type).toBe('password');
    expect(adresse.placeholder).toBe('https://monentreprise.odoo.com');
    // Où trouver la clé, et ce qu'elle donne comme droits.
    expect(screen.getByText(/Sécurité du compte/)).toBeInTheDocument();
    expect(screen.getByText(/mêmes droits que cet utilisateur/)).toBeInTheDocument();
  });

  it('refuse une adresse sans http(s) et garde Installer inactif', () => {
    const { adresse, base, cle, installer } = ouvrir();
    fireEvent.change(base, { target: { value: 'exemple-prod' } });
    fireEvent.change(cle, { target: { value: 'cle-de-test' } });
    fireEvent.change(adresse, { target: { value: 'exemple.odoo.com' } });
    expect(screen.getByRole('alert')).toHaveTextContent('https://');
    expect(installer).toBeDisabled();

    fireEvent.change(adresse, { target: { value: 'http://192.168.1.20:8069' } });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(installer).toBeEnabled();
  });

  it('Installer reste inactif tant qu’un champ manque ou n’a que des espaces', () => {
    const { adresse, base, cle, installer } = ouvrir();
    fireEvent.change(adresse, { target: { value: 'https://exemple.odoo.com' } });
    fireEvent.change(cle, { target: { value: 'cle-de-test' } });
    expect(installer).toBeDisabled();
    fireEvent.change(base, { target: { value: '   ' } });
    expect(installer).toBeDisabled();
  });

  it('envoie les trois réglages, sans les espaces d’un copier-coller', () => {
    const { adresse, base, cle, installer, onSubmit } = ouvrir();
    fireEvent.change(adresse, { target: { value: ' https://exemple.odoo.com ' } });
    fireEvent.change(base, { target: { value: 'exemple-prod ' } });
    fireEvent.change(cle, { target: { value: ' cle-de-test' } });
    fireEvent.click(installer);
    expect(onSubmit).toHaveBeenCalledWith({
      ODOO_URL: 'https://exemple.odoo.com',
      ODOO_DB: 'exemple-prod',
      ODOO_API_KEY: 'cle-de-test',
    });
  });
});
