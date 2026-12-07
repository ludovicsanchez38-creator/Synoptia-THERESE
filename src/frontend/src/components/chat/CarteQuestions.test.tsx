/** 17 octies (0.91, Ludo 06/12 « comme dans Claude ») : la carte des questions de Thérèse. */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { QuestionTherese } from '../../lib/questionsTherese';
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
});
