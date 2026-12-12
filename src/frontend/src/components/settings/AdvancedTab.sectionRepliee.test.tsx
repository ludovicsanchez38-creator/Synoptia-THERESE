/**
 * B-357 (05/09/2026) : le bouton d'une section repliée référençait par
 * aria-controls un panneau démonté du DOM. Le panneau reste monté et masqué.
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { AdvancedTab } from './AdvancedTab';

describe('AdvancedTab : aria-controls d’une section repliée (B-357)', () => {
  it('le panneau référencé existe replié (masqué) et s’affiche déplié', () => {
    render(<AdvancedTab stats={null} workingDir={null} onSelectWorkingDir={() => {}} />);
    const bouton = screen.getByRole('button', { name: 'Comportement au lancement' });
    expect(bouton).toHaveAttribute('aria-expanded', 'false');

    const panneau = document.getElementById(bouton.getAttribute('aria-controls')!);
    expect(panneau).not.toBeNull();
    expect(panneau).toHaveAttribute('hidden');

    fireEvent.click(bouton);
    expect(bouton).toHaveAttribute('aria-expanded', 'true');
    expect(panneau).not.toHaveAttribute('hidden');
  });

  it('indique la portée du réglage Dossier de travail quand Filesystem est déjà installé', () => {
    render(<AdvancedTab stats={null} workingDir="/essai/Travail" onSelectWorkingDir={() => {}} />);
    expect(screen.getByText('/essai/Travail')).toBeVisible();
    const texte = screen.getByText(/le connecteur Fichiers \(Filesystem\) du catalogue/i);
    expect(texte).toBeVisible();
    expect(texte).toHaveTextContent('L’explorateur s’ouvre sur ce dossier.');
    expect(texte).toHaveTextContent('ce dossier remplace le précédent dans ses réglages');
    expect(texte).toHaveTextContent('Si le connecteur était actif, THÉRÈSE tente de le relancer.');
    expect(screen.queryByText(/conserve les dossiers/i)).not.toBeInTheDocument();
  });

  it('annonce la portée du choix dès le premier passage sur Parcourir', () => {
    render(<AdvancedTab stats={null} workingDir={null} onSelectWorkingDir={() => {}} />);
    const bouton = screen.getByRole('button', { name: 'Parcourir' });
    expect(bouton).toHaveAccessibleDescription(
      /Si tu as installé le connecteur Fichiers \(Filesystem\) du catalogue, ce dossier remplace le précédent.*Si le connecteur était actif/
    );
  });

  it('montre le dossier et la portée de Parcourir au clavier sans déplacer la cible du clic', () => {
    const choisir = vi.fn();
    render(<AdvancedTab stats={null} workingDir="/essai/Travail" onSelectWorkingDir={choisir} />);
    const bouton = screen.getByRole('button', { name: 'Parcourir' });
    const groupe = screen.getByText('Dossier de travail').parentElement!.parentElement!;
    expect(groupe).toContainElement(screen.getByText('/essai/Travail'));
    expect(groupe).toHaveClass('scroll-mb-2');
    expect(groupe).toContainElement(document.getElementById(bouton.getAttribute('aria-describedby')!));
    const montrer = vi.fn();
    groupe.scrollIntoView = montrer;
    const clavier = vi.spyOn(bouton, 'matches').mockReturnValue(false);
    fireEvent.focus(bouton);
    expect(montrer).not.toHaveBeenCalled();
    fireEvent.click(bouton);
    expect(choisir).toHaveBeenCalledTimes(1);
    clavier.mockReturnValue(true);
    fireEvent.focus(bouton);
    expect(clavier).toHaveBeenCalledWith(':focus-visible');
    expect(montrer).toHaveBeenCalledWith({ block: 'nearest' });
    expect(choisir).toHaveBeenCalledTimes(1);
  });
});
