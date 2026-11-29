import { describe, expect, it } from 'vitest';
import { nombreMessagesManquants } from './conversationTronquee';

describe('nombreMessagesManquants', () => {
  it('est vraie quand le listing annonce plus que la fenêtre chargée', () => {
    expect(
      nombreMessagesManquants({ messageCount: 110, messages: { length: 100 } }),
    ).toBe(10);
  });

  it('est fausse quand tout le fil est à l’écran', () => {
    expect(
      nombreMessagesManquants({ messageCount: 12, messages: { length: 12 } }),
    ).toBe(0);
  });

  it('est fausse sans conversation', () => {
    expect(nombreMessagesManquants(null)).toBe(0);
  });
});
