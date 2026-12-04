import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { CapabilityCenter } from './CapabilityCenter';

describe('j89-competences-001, choix q4 et q5', () => {
  it('trouve Compétences et ouvre son écran depuis le tiroir', () => {
    const onChoose = vi.fn();
    render(<CapabilityCenter onChoose={onChoose} onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText('Rechercher une capacité'), { target: { value: 'compétences' } });
    fireEvent.click(screen.getByRole('button', { name: /^Compétences/ }));
    expect(onChoose).toHaveBeenCalledOnce();
    expect(onChoose).toHaveBeenCalledWith(expect.objectContaining({
      id: 'skills-commands',
      destination: { kind: 'competences' },
    }));
  });
});
