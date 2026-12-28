import { cleanup, render } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { useChatStore } from '../../stores/chatStore';
import { useToolConfirmationStore } from '../../stores/toolConfirmationStore';
import { ToolConfirmationCard } from './ToolConfirmationCard';

/**
 * Relecture du 28/12/2026 : la carte dit-elle le moment que le moteur enregistre ? Le moteur fige des instants en UTC ; ici, l'heure
 * de Paris est calculée à la main (heure d'été du dernier dimanche de mars au dernier dimanche d'octobre), sans la bibliothèque.
 */
const JOURS = ['dimanche', 'lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi'];
const MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
const MINUTE = 60_000;
const JOUR = 1440 * MINUTE;

const dernierDimanche = (annee: number, mois: number) => {
  const fin = new Date(Date.UTC(annee, mois + 1, 0));
  return Date.UTC(annee, mois, fin.getUTCDate() - fin.getUTCDay(), 1);
};
/** Heure murale de Paris, portée par un nombre comme si elle était en UTC, vers l'instant réel. */
const versUtc = (mural: number) => {
  const annee = new Date(mural).getUTCFullYear();
  const ete = mural - 120 * MINUTE;
  return new Date(ete >= dernierDimanche(annee, 2) && ete < dernierDimanche(annee, 9) ? ete : mural - 60 * MINUTE).toISOString().replace('.000Z', 'Z');
};
const deux = (n: number) => String(n).padStart(2, '0');
const jour = (mural: number) => {
  const d = new Date(mural);
  return `${JOURS[d.getUTCDay()]} ${d.getUTCDate() === 1 ? '1er' : d.getUTCDate()} ${MOIS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
};
const heure = (mural: number) => `${deux(new Date(mural).getUTCHours())}:${deux(new Date(mural).getUTCMinutes())}`;

function texteDeLaCarte(start: string, end: string): string {
  useChatStore.setState({ currentConversationId: 'fil' });
  useToolConfirmationStore.setState({
    pending: [{
      confirmation_id: 'c1', tool_name: 'create_calendar_event', conversationId: 'fil',
      arguments: { summary: 'Zoé', start, end, timezone: 'Europe/Paris', _confirmation_destination: { calendar_id: 'local', calendar_name: 'Mon calendrier', provider: 'local' } },
    }],
  } as never);
  const { container } = render(<ToolConfirmationCard />);
  const texte = (container.textContent ?? '').replace(/[\u00a0\u202f]/gu, ' ');
  cleanup();
  return texte;
}

afterEach(() => useToolConfirmationStore.setState({ pending: [] }));

describe('Le moment écrit sur la carte', () => {
  it('est celui de Paris, à des dates tirées sur deux ans (graine 94)', () => {
    let graine = 94;
    const tirer = (n: number) => { graine = (graine * 48271) % 2147483647; return graine % n; };
    for (let i = 0; i < 90; i++) {
      const debut = Date.UTC(2026, 0, 1) + tirer(730) * JOUR + tirer(48) * 30 * MINUTE;
      const saut = new Date(debut).getUTCHours() === 2 || new Date(debut).getUTCHours() === 0;
      if (saut) continue; // Deux heures du matin n'existe pas toujours, minuit fait une journée.
      const fin = debut + (1 + tirer(6)) * 30 * MINUTE;
      const texte = texteDeLaCarte(versUtc(debut), versUtc(fin));
      expect(texte, `${versUtc(debut)}`).toContain(`Début : ${jour(debut).replace(' 1er ', ' 1 ')} à ${heure(debut)}`.replace(' 1 ', texte.includes(' 1er ') ? ' 1er ' : ' 1 '));
      expect(texte).toContain(`à ${heure(fin)}`);
    }
  });

  it('nomme le premier et le dernier jour d’une fermeture', () => {
    for (const [premier, jours] of [[Date.UTC(2026, 11, 24), 9], [Date.UTC(2027, 2, 27), 2], [Date.UTC(2027, 9, 30), 1], [Date.UTC(2027, 0, 11), 4], [Date.UTC(2027, 6, 14), 0]]) {
      const dernier = premier + jours * JOUR;
      for (const fin of [dernier + 1439 * MINUTE, dernier + JOUR]) {
        const texte = texteDeLaCarte(versUtc(premier), versUtc(fin));
        expect(texte).toContain(jours ? `Journée entière : du ${jour(premier)} au ${jour(dernier)}` : `Journée entière : ${jour(premier)}`);
      }
    }
  });
});
