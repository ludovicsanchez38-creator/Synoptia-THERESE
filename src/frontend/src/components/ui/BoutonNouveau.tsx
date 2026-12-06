/**
 * THÉRÈSE 0.90, lot 4 : un seul style de bouton « Nouveau » dans toutes les
 * vues (Mail, Agenda, Clients, Contacts, Tâches, Devis et factures, Projets,
 * Documents). Plein, taille moyenne, un plus devant : la création se repère
 * au même endroit et sous la même forme d'une vue à l'autre.
 */
import { forwardRef } from 'react';
import { Plus } from '../../lib/icones';

import { cn } from '../../lib/utils';
import { Button, type ButtonProps } from './Button';

export const BoutonNouveau = forwardRef<HTMLButtonElement, Omit<ButtonProps, 'variant' | 'size'>>(
  ({ children, className, type = 'button', ...props }, ref) => (
    <Button ref={ref} type={type} variant="primary" size="md" className={cn('gap-2', className)} data-bouton-nouveau="" {...props}>
      <Plus aria-hidden="true" className="h-4 w-4 shrink-0" />
      {children}
    </Button>
  ),
);
BoutonNouveau.displayName = 'BoutonNouveau';
