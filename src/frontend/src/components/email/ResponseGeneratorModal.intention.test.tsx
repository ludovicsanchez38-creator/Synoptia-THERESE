import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '../../services/api';
import { getVoiceLocalPreference, getVoiceLocalStatus } from '../../services/api/voice';
import { ResponseGeneratorModal } from './ResponseGeneratorModal';

vi.mock('../../services/api', () => ({ generateEmailResponse: vi.fn() }));
vi.mock('../../services/api/voice', () => ({
  getVoiceLocalPreference: vi.fn(() => true),
  getVoiceLocalStatus: vi.fn().mockResolvedValue({ ready: true }),
  transcribeLocalAudio: vi.fn(),
}));
vi.mock('../chat/VoiceDictationButton', () => ({
  VoiceDictationButton: ({ onTranscript, localOnly }: {
    onTranscript: (texte: string) => void;
    localOnly?: boolean;
  }) => <button type="button" onClick={() => {
    if (localOnly) onTranscript('Demande aussi le diamètre de la bride.');
  }}>Dicter la consigne</button>,
}));

const generer = vi.mocked(api.generateEmailResponse);
const props = { messageId: 'pompe', accountId: 'atelier', onClose: vi.fn(), onUseResponse: vi.fn() };

beforeEach(() => {
  generer.mockReset().mockResolvedValue({
    message_id: 'pompe', draft: 'Brouillon fictif', tone: 'formal', length: 'medium',
  });
  vi.mocked(getVoiceLocalPreference).mockReturnValue(true);
  vi.mocked(getVoiceLocalStatus).mockClear();
});

describe('n-B-078 : consigne avant rédaction', () => {
  it('affiche la fenêtre de consigne dès son ouverture', async () => {
    render(<ResponseGeneratorModal {...props} isOpen />);
    const dialogue = screen.getByRole('dialog', { name: 'Génération de réponse email' });
    expect(dialogue).not.toHaveStyle({ opacity: '0' });
    await screen.findByRole('button', { name: 'Dicter la consigne' });
  });

  it('attend le clic, ajoute la dictée locale au texte puis transmet la consigne', async () => {
    render(<ResponseGeneratorModal {...props} isOpen />);
    const champ = screen.getByRole('textbox', { name: 'Ce que je veux répondre' });
    expect(generer).not.toHaveBeenCalled();
    fireEvent.change(champ, { target: { value: '  Propose une visite jeudi.  ' } });
    fireEvent.click(await screen.findByRole('button', { name: 'Dicter la consigne' }));
    expect(champ).toHaveValue('Propose une visite jeudi.\nDemande aussi le diamètre de la bride.');
    fireEvent.click(screen.getByRole('button', { name: 'Générer' }));
    expect(generer).toHaveBeenCalledExactlyOnceWith(
      'pompe', 'atelier', 'formal', 'medium', 'Propose une visite jeudi.\nDemande aussi le diamètre de la bride.',
    );
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Brouillon de réponse' })).toHaveValue('Brouillon fictif'));
  });

  it('réinitialise la consigne sur un autre compte et peut générer sans elle', async () => {
    const vue = render(<ResponseGeneratorModal {...props} isOpen />);
    fireEvent.change(screen.getByRole('textbox', { name: 'Ce que je veux répondre' }), { target: { value: 'Note pour le premier compte' } });
    vue.rerender(<ResponseGeneratorModal {...props} accountId="second-compte" isOpen />);
    expect(screen.getByRole('textbox', { name: 'Ce que je veux répondre' })).toHaveValue('');
    fireEvent.click(screen.getByRole('button', { name: 'Générer' }));
    expect(generer).toHaveBeenCalledExactlyOnceWith('pompe', 'second-compte', 'formal', 'medium');
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Brouillon de réponse' })).toHaveValue('Brouillon fictif'));
  });

  it('la saisie reste disponible si la voix locale est désactivée', () => {
    vi.mocked(getVoiceLocalPreference).mockReturnValue(false);
    render(<ResponseGeneratorModal {...props} isOpen />);
    expect(screen.getByRole('textbox', { name: 'Ce que je veux répondre' })).toBeEnabled();
    expect(screen.queryByRole('button', { name: 'Dicter la consigne' })).not.toBeInTheDocument();
    expect(getVoiceLocalStatus).not.toHaveBeenCalled();
  });
});
