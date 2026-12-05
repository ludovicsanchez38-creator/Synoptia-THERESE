import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';
it('B-1072 : contrat du libellé ou de la structure', () => {
  const source = readFileSync('src/components/prototype/PrototypeConversationDrawer.tsx', 'utf8');
  // 0.90 : le tiroir s'ancre contre la barre de gauche, dont la largeur varie
  // (repliée 3,5 rem = l'ancien left-14, dépliée 15 rem).
  expect(source.includes('left-[var(--largeur-barre,3.5rem)]')).toBe(true); expect(source.includes('left-16')).toBe(false);
});
