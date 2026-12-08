/**
 * 0.90.2 (Bruno, Mistral et Synthetic) : trois demandes sans confirmer, puis
 * Paramètres ; les cartes (retirées et en attente) restaient dessinées par-dessus
 * la fenêtre, masquaient son texte, et leur « Fermer » ne répondait pas.
 * Cause : le calque des cartes était au niveau WIZARD (z-70), au-dessus de
 * toute fenêtre modale (z-50, z-60) et de son voile.
 *
 * jsdom ne calcule aucun empilement : ces tests prouvent la règle (le niveau
 * du calque est sous le voile le plus bas des fenêtres modales, et chaque
 * voile plein écran du code est au moins à ce niveau), pas ce qui est vu à
 * l'écran.
 */
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';

import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { Z_LAYER } from '../../styles/z-layers';
import { CommonToolConfirmationLayer } from './CommonToolConfirmationLayer';

function niveau(classe: string): number {
  const trouve = /(?:^|\s)z-(?:\[(\d+)\]|(\d+))(?:\s|$)/.exec(classe);
  if (!trouve) throw new Error(`aucun niveau z dans « ${classe} »`);
  return Number(trouve[1] ?? trouve[2]);
}

function fichiersTsx(dossier: string): string[] {
  return readdirSync(dossier).flatMap((nom) => {
    const chemin = join(dossier, nom);
    if (statSync(chemin).isDirectory()) return fichiersTsx(chemin);
    return /\.tsx$/.test(nom) && !/\.test\.tsx$/.test(nom) ? [chemin] : [];
  });
}

describe('0.90.2 : les cartes de confirmation restent sous les fenêtres modales', () => {
  beforeEach(() => {
    useChatStore.setState({ currentConversationId: 'fil' });
    useToolConfirmationStore.setState({
      pending: [
        { confirmation_id: 'ancien', conversationId: 'fil', tool_name: 'create_task', tour: 1, retiree: true,
          arguments: { title: 'Devis vendredi' } },
        { confirmation_id: 'nouveau', conversationId: 'fil', tool_name: 'create_task', tour: 2,
          arguments: { title: 'Devis lundi' } },
      ],
      enCours: {},
    });
  });

  it('le calque des cartes est sous le voile et sous chaque fenêtre modale', () => {
    render(<CommonToolConfirmationLayer />);
    const calque = niveau(screen.getByTestId('common-tool-confirmation-layer').className);
    for (const fenetre of [Z_LAYER.BACKDROP, Z_LAYER.MODAL, Z_LAYER.MODAL_NESTED]) {
      expect(calque).toBeLessThan(niveau(fenetre));
    }
    // Il reste au-dessus des volets coulissants et des menus, comme avant.
    expect(calque).toBeGreaterThan(niveau(Z_LAYER.SIDEBAR));
    expect(calque).toBeGreaterThan(niveau(Z_LAYER.DROPDOWN));
  });

  it('les autres couches gardent leur ordre', () => {
    expect([
      Z_LAYER.INTERNAL, Z_LAYER.DROPDOWN, Z_LAYER.SIDEBAR, Z_LAYER.BACKDROP, Z_LAYER.MODAL,
      Z_LAYER.MODAL_NESTED, Z_LAYER.WIZARD, Z_LAYER.COMMAND_PALETTE, Z_LAYER.TOAST,
      Z_LAYER.ONBOARDING, Z_LAYER.ONBOARDING_TOP,
    ].map(niveau)).toEqual([10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 101]);
  });

  it('tout voile plein écran écrit en dur dans le code est au-dessus du calque', () => {
    render(<CommonToolConfirmationLayer />);
    const calque = niveau(screen.getByTestId('common-tool-confirmation-layer').className);
    const racine = join(__dirname, '..', '..');
    const voiles = fichiersTsx(racine).flatMap((fichier) =>
      [...readFileSync(fichier, 'utf-8').matchAll(/fixed inset-0[^"'`]*?\sz-(?:\[(\d+)\]|(\d+))/g)]
        .map((m) => ({ fichier, z: Number(m[1] ?? m[2]) })));
    expect(voiles.length).toBeGreaterThan(0);
    expect(voiles.filter((v) => v.z <= calque)).toEqual([]);
  });
});
