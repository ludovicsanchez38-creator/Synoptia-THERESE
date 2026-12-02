import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { getVoiceLocalStatus, synthesizeSpeech, type VoiceLocalStatus } from '../../services/api/voice';
import { LectureDesReponses } from './LectureDesReponses';
import { MessageBubble } from './MessageBubble';

vi.mock('../../services/api/voice', () => ({
  getVoiceLocalStatus: vi.fn(),
  synthesizeSpeech: vi.fn(),
}));

const wav = { arrayBuffer: async () => new ArrayBuffer(16) } as Blob;

class ContexteDeRecette {
  static instances: ContexteDeRecette[] = [];

  destination = {};
  resume = vi.fn().mockResolvedValue(undefined);
  close = vi.fn().mockResolvedValue(undefined);
  decodeAudioData = vi.fn().mockResolvedValue({});
  source = {
    buffer: null,
    start: vi.fn(),
    connect: vi.fn(),
    disconnect: vi.fn(),
    onended: null as (() => void) | null,
  };
  createBufferSource = vi.fn(() => this.source);

  constructor() {
    ContexteDeRecette.instances.push(this);
  }
}

function bulles(conversationId = 'c1', isStreaming = false) {
  const timestamp = new Date('2026-12-02T08:00:00Z');
  return (
    <LectureDesReponses conversationId={conversationId}>
      <MessageBubble message={{ id: 'm1', role: 'assistant', content: 'Voici la mesure.', timestamp, isStreaming }} />
      <MessageBubble message={{ id: 'm2', role: 'assistant', content: 'Voici le débit.', timestamp }} />
    </LectureDesReponses>
  );
}

describe('lecture locale des réponses du chat', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    ContexteDeRecette.instances = [];
    vi.stubGlobal('AudioContext', ContexteDeRecette);
    vi.mocked(getVoiceLocalStatus).mockResolvedValue({
      tts_available: true, tts_voice_downloaded: true,
    } as VoiceLocalStatus);
    vi.mocked(synthesizeSpeech).mockResolvedValue(wav);
  });

  afterEach(() => vi.unstubAllGlobals());

  it('attend la fin du flux et le choix explicite de la personne', () => {
    const { rerender } = render(bulles('c1', true));
    expect(screen.getAllByRole('button', { name: 'Écouter la réponse' })).toHaveLength(1);
    rerender(bulles());
    expect(screen.getAllByRole('button', { name: 'Écouter la réponse' })).toHaveLength(2);
    expect(synthesizeSpeech).not.toHaveBeenCalled();
  });

  it('annule une synthèse encore en cours en changeant de conversation', async () => {
    let recevoir!: (blob: Blob) => void;
    vi.mocked(synthesizeSpeech).mockReturnValueOnce(new Promise((resoudre) => { recevoir = resoudre; }));
    const { rerender } = render(bulles());
    fireEvent.click(screen.getAllByRole('button', { name: 'Écouter la réponse' })[0]);
    await waitFor(() => expect(synthesizeSpeech).toHaveBeenCalledTimes(1));
    const signal = vi.mocked(synthesizeSpeech).mock.lastCall?.[2];
    rerender(bulles('c2'));
    expect(signal?.aborted).toBe(true);
    await act(async () => recevoir(wav));
    expect(ContexteDeRecette.instances[0].close).toHaveBeenCalledTimes(1);
    expect(ContexteDeRecette.instances[0].decodeAudioData).not.toHaveBeenCalled();
    expect(screen.getByRole('status')).toHaveTextContent('Lecture arrêtée');
  });

  it('coupe la première réponse avant la suivante et annonce la fin naturelle', async () => {
    render(bulles());
    fireEvent.click(screen.getAllByRole('button', { name: 'Écouter la réponse' })[0]);
    await waitFor(() => expect(ContexteDeRecette.instances[0].source.start).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByRole('button', { name: 'Écouter la réponse' }));
    expect(ContexteDeRecette.instances[0].source.disconnect).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(ContexteDeRecette.instances[1].source.start).toHaveBeenCalledTimes(1));
    expect(screen.getByRole('status')).toHaveTextContent('Lecture en cours');
    act(() => ContexteDeRecette.instances[1].source.onended?.());
    expect(screen.getByRole('status')).toHaveTextContent('Lecture terminée');
    expect(ContexteDeRecette.instances[1].close).toHaveBeenCalledTimes(1);
  });
});
