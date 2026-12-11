/** 17 octies (0.91, Ludo 06/12 « comme dans Claude ») : la carte des questions de Thérèse. */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { QuestionTherese } from '../../lib/questionsTherese';

// Relance 19h40 : la dictée du chat, réutilisée dans chaque champ libre.
vi.mock('./VoiceDictationButton', () => ({
  VoiceDictationButton: ({ onTranscript, disabled, testId }: { onTranscript: (t: string) => void; disabled?: boolean; testId?: string }) => (
    <button type="button" data-testid={testId} disabled={disabled} onClick={() => onTranscript('dicté au micro')}>Dicter</button>
  ),
}));

import { CarteQuestions } from './CarteQuestions';

const FORMAT: QuestionTherese = { intitule: 'Quel format ?', choix: ['Word', 'PowerPoint', 'Excel'], multiple: false, libre: true };
const TITRE: QuestionTherese = { intitule: 'Quel titre ?', choix: [], multiple: false, libre: true };
const PARTIES: QuestionTherese = { intitule: 'Quelles parties ?', choix: ['Contexte', 'Chiffres'], multiple: true, libre: false };

describe('CarteQuestions (17 octies)', () => {
  it('une seule question : un clic sur un choix envoie la réponse tout de suite', () => {
    const onRepondre = vi.fn();
    render(<CarteQuestions questions={[FORMAT]} onRepondre={onRepondre} />);
    fireEvent.click(screen.getByRole('button', { name: 'PowerPoint' }));
    expect(onRepondre).toHaveBeenCalledWith('PowerPoint');
    // Une fois répondue, la carte ne renvoie plus rien.
    expect(screen.getByRole('button', { name: 'Word' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Word' }));
    expect(onRepondre).toHaveBeenCalledTimes(1);
  });

  it('une seule question : la réponse libre part avec Entrée', () => {
    const onRepondre = vi.fn();
    render(<CarteQuestions questions={[FORMAT]} onRepondre={onRepondre} />);
    const champ = screen.getByRole('textbox', { name: /Quel format \? .*autre réponse/i });
    fireEvent.change(champ, { target: { value: 'Un PDF' } });
    fireEvent.keyDown(champ, { key: 'Enter' });
    expect(onRepondre).toHaveBeenCalledWith('Un PDF');
  });

  it('plusieurs questions : on choisit, on tape, puis « Envoyer les réponses » part en un seul message', () => {
    const onRepondre = vi.fn();
    render(<CarteQuestions questions={[FORMAT, TITRE, PARTIES]} onRepondre={onRepondre} />);
    const envoyer = screen.getByRole('button', { name: 'Envoyer les réponses' });
    expect(envoyer).toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: 'Word' }));
    expect(onRepondre).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Word' })).toHaveAttribute('aria-pressed', 'true');
    // Choix unique : un second clic remplace le premier.
    fireEvent.click(screen.getByRole('button', { name: 'Excel' }));
    expect(screen.getByRole('button', { name: 'Word' })).toHaveAttribute('aria-pressed', 'false');

    fireEvent.change(screen.getByRole('textbox', { name: /Quel titre \?/ }), { target: { value: 'Bilan 2026' } });
    fireEvent.click(screen.getByRole('button', { name: 'Contexte' }));
    fireEvent.click(screen.getByRole('button', { name: 'Chiffres' }));
    // libre: false avec des choix : pas de champ pour cette question.
    expect(screen.queryByRole('textbox', { name: /Quelles parties/ })).toBeNull();

    fireEvent.click(envoyer);
    expect(onRepondre).toHaveBeenCalledWith('Quel format ? Excel\nQuel titre ? Bilan 2026\nQuelles parties ? Contexte, Chiffres');
    expect(screen.getByText('Réponses envoyées')).toBeInTheDocument();
  });

  it('remplace le format choisi par la réponse libre, au clavier comme en dictée', () => {
    const onRepondre = vi.fn();
    render(<CarteQuestions questions={[FORMAT, TITRE]} onRepondre={onRepondre} />);
    const word = screen.getByRole('button', { name: 'Word' });
    const autre = screen.getByRole('textbox', { name: /Quel format \? .*autre réponse/i });
    fireEvent.change(screen.getByRole('textbox', { name: /Quel titre/ }), { target: { value: 'Budget' } });
    fireEvent.click(word);
    fireEvent.change(autre, { target: { value: 'PDF' } });
    expect(word).toHaveAttribute('aria-pressed', 'false');
    fireEvent.click(word);
    expect(autre).toHaveValue('');
    expect(word).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByTestId('question-0-dictee'));
    expect(word).toHaveAttribute('aria-pressed', 'false');
    expect(onRepondre).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Envoyer les réponses' }));
    expect(onRepondre).toHaveBeenCalledTimes(1);
    expect(onRepondre).toHaveBeenCalledWith('Quel format ? dicté au micro\nQuel titre ? Budget');
  });

  it('envoie le dernier format seul et conserve les compléments des choix multiples', () => {
    const onRepondre = vi.fn();
    render(<CarteQuestions questions={[FORMAT, { ...PARTIES, libre: true }]} onRepondre={onRepondre} />);
    fireEvent.click(screen.getByRole('button', { name: 'Word' }));
    fireEvent.change(screen.getByRole('textbox', { name: /Quel format/ }), { target: { value: 'PDF' } });
    fireEvent.click(screen.getByRole('button', { name: 'Contexte' }));
    fireEvent.change(screen.getByRole('textbox', { name: /Quelles parties/ }), { target: { value: 'Annexes' } });
    fireEvent.click(screen.getByRole('button', { name: 'Chiffres' }));
    fireEvent.click(screen.getByRole('button', { name: 'Envoyer les réponses' }));
    expect(onRepondre).toHaveBeenCalledTimes(1);
    expect(onRepondre).toHaveBeenCalledWith('Quel format ? PDF\nQuelles parties ? Contexte, Chiffres, Annexes');
  });

  it('carte désactivée (réponse déjà donnée dans la conversation) : rien ne part', () => {
    const onRepondre = vi.fn();
    render(<CarteQuestions questions={[FORMAT]} onRepondre={onRepondre} desactivee />);
    fireEvent.click(screen.getByRole('button', { name: 'Word' }));
    expect(onRepondre).not.toHaveBeenCalled();
  });

  it('si la réponse n’a pas pu partir (brouillon en cours), la carte reste active', () => {
    const onRepondre = vi.fn(() => false);
    render(<CarteQuestions questions={[FORMAT]} onRepondre={onRepondre} />);
    fireEvent.click(screen.getByRole('button', { name: 'Word' }));
    expect(onRepondre).toHaveBeenCalledWith('Word');
    expect(screen.getByRole('button', { name: 'Word' })).not.toBeDisabled();
  });

  it('chaque champ libre a sa dictée, qui complète le texte sans l’écraser', () => {
    const onRepondre = vi.fn();
    render(<CarteQuestions questions={[FORMAT, TITRE, PARTIES]} onRepondre={onRepondre} />);
    // PARTIES n'a pas de champ libre : pas de micro pour elle.
    expect(screen.getAllByRole('button', { name: 'Dicter' })).toHaveLength(2);
    const titre = screen.getByRole('textbox', { name: /Quel titre \?/ });
    fireEvent.change(titre, { target: { value: 'Bilan' } });
    fireEvent.click(screen.getByTestId('question-1-dictee'));
    expect(titre).toHaveValue('Bilan dicté au micro');
    fireEvent.click(screen.getByTestId('question-0-dictee'));
    expect(screen.getByRole('textbox', { name: /Quel format \? .*autre réponse/i })).toHaveValue('dicté au micro');
  });
});
