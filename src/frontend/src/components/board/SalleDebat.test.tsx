import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { SalleDebat, type PlaceSalle } from './SalleDebat';

const portraits = [
  ['therese', 'Thérèse', '0.48% 1.42%'],
  ['analyst', 'Analyste', '33.49% 1.42%'],
  ['strategist', 'Stratège', '66.51% 1.42%'],
  ['devil', 'Avocat du diable', '99.52% 1.42%'],
  ['pragmatic', 'Pragmatique', '0.48% 98.58%'],
  ['visionary', 'Visionnaire', '33.49% 98.58%'],
];

const places: PlaceSalle[] = portraits.map(([id, personnage]) => ({
  id, personnage, fournisseur: 'Ollama', modele: 'local-' + id, etat: 'table',
}));

function bouton(personnage: string) {
  return screen.getByRole('button', { name: new RegExp('^' + personnage + '\\b', 'i') });
}

describe('Salle du débat', () => {
  it('attribue les six portraits par rôle même si les places arrivent en désordre', () => {
    render(<SalleDebat places={[...places].reverse()} onOuvrirFiche={vi.fn()} />);
    const liste = screen.getByRole('list', { name: 'Participants' });
    expect(within(liste).getAllByRole('button')).toHaveLength(7);
    for (const [id, personnage, position] of portraits) {
      const place = bouton(personnage);
      expect(place).toHaveAccessibleName(new RegExp('local-' + id + '.*Ollama.*À table'));
      const portrait = place.querySelector<HTMLElement>('[style*="background-image"]');
      expect(portrait?.style.backgroundImage).toContain('/prototype/therese-character-atlas-v1.png');
      expect(portrait?.style.backgroundPosition).toBe(position);
    }
    expect(bouton('Vous').querySelector('[style*="background-image"]')).toBeNull();
  });

  it('laisse les sept fiches accessibles avec et sans le décor', () => {
    const ouvrir = vi.fn();
    render(<SalleDebat places={places} onOuvrirFiche={ouvrir} />);
    for (const action of ['Replier la salle', 'Voir la salle']) {
      const commande = screen.getByRole('button', { name: action });
      expect(commande).toHaveAttribute('aria-expanded', String(action === 'Replier la salle'));
      for (const [id, personnage] of [...portraits, ['vous', 'Vous']]) {
        fireEvent.click(bouton(personnage));
        expect(ouvrir).toHaveBeenLastCalledWith(id);
      }
      fireEvent.click(commande);
    }
    expect(screen.getByRole('button', { name: 'Replier la salle' })).toBeVisible();
  });

  it('reste stable quand la barre de défilement du volet prend ou rend huit pixels', () => {
    render(<SalleDebat places={places} onOuvrirFiche={vi.fn()} />);
    const cadre = screen.getByRole('region', { name: 'Salle du débat' });
    const bascule = screen.getByRole('button', { name: /la salle$/ });
    function mesurer(largeur: number, ouverte: boolean) {
      Object.defineProperty(cadre, 'clientWidth', { configurable: true, value: largeur });
      fireEvent.resize(window);
      expect(bascule).toHaveAttribute('aria-expanded', String(ouverte));
    }

    mesurer(400, true);
    const analyste = bouton('Analyste');
    act(() => analyste.focus());
    mesurer(392, true);
    mesurer(400, true);
    expect(analyste).toHaveFocus();
    mesurer(360, false);
    mesurer(368, false);
    fireEvent.click(bascule);
    mesurer(360, true);
    mesurer(440, true);
    fireEvent.click(bascule);
    mesurer(448, false);
  });

  it('garde le focus et renouvelle la raison de la main au fil des relances', async () => {
    const ouvrir = vi.fn();
    const salle = (etat: PlaceSalle['etat'], raison?: string) => (
      <SalleDebat
        places={places.map(p => p.id === 'devil' ? { ...p, etat, raison } : p)}
        onOuvrirFiche={ouvrir}
      />
    );
    const raison = '<b>Il reste un risque.</b>';
    const { rerender } = render(salle('main', raison));
    const avocat = bouton('Avocat du diable');
    expect(avocat).toHaveAccessibleName(/Main levée.*Il reste un risque/);
    fireEvent.mouseEnter(avocat);
    expect(screen.getByText(raison)).toBeVisible();
    fireEvent.mouseLeave(avocat);
    expect(screen.queryByText(raison)).toBeNull();
    act(() => avocat.focus());
    expect(await screen.findByText(raison)).toBeVisible();
    rerender(salle('main', 'Autre risque'));
    expect(screen.queryByText(raison)).toBeNull();
    expect(screen.getByText('Autre risque')).toBeVisible();
    rerender(salle('parole', 'Autre risque'));
    expect(avocat).toHaveFocus();
    expect(avocat).toHaveAccessibleName(/A la parole/);
    expect(avocat).not.toHaveAccessibleName(/Autre risque/);
    expect(screen.queryByText('Autre risque')).toBeNull();
  });

  it('relie la fiche ouverte au seul bouton concerné, même après repli', () => {
    const ouvrir = vi.fn();
    const { rerender } = render(
      <SalleDebat places={places} onOuvrirFiche={ouvrir} ficheOuverte={{ place: 'devil', panneau: 'fiche' }} />
    );
    fireEvent.click(screen.getByRole('button', { name: 'Replier la salle' }));
    expect(bouton('Avocat du diable')).toHaveAttribute('aria-expanded', 'true');
    expect(bouton('Avocat du diable')).toHaveAttribute('aria-controls', 'fiche');
    expect(bouton('Analyste')).toHaveAttribute('aria-expanded', 'false');
    expect(bouton('Analyste')).not.toHaveAttribute('aria-controls');
    rerender(<SalleDebat places={places} onOuvrirFiche={ouvrir} />);
    expect(bouton('Avocat du diable')).toHaveAttribute('aria-expanded', 'false');
    expect(bouton('Avocat du diable')).not.toHaveAttribute('aria-controls');
  });

  it('ne retire pas le motif entre l’appui sur la commande suivante et son relâchement', () => {
    const raison = 'Le coût du samedi reste à préciser.';
    const salle = (main: boolean) => (
      <>
        <SalleDebat
          places={places.map(p => main && p.id === 'analyst' ? { ...p, etat: 'main', raison } : p)}
          onOuvrirFiche={vi.fn()}
        />
        <button type="button">Fermer la fiche</button>
      </>
    );
    const { rerender } = render(salle(true));
    const analyste = bouton('Analyste');
    const fermer = bouton('Fermer la fiche');
    act(() => analyste.focus());
    fireEvent.pointerDown(fermer);
    act(() => fermer.focus());
    expect(fermer).toHaveFocus();
    expect(screen.getByText(raison)).toBeVisible();
    rerender(salle(false));
    expect(analyste).toHaveAccessibleName(/À table/);
    expect(screen.getByText(raison)).toBeVisible();
    fireEvent.pointerUp(fermer);
    fireEvent.click(fermer);
    expect(screen.queryByText(raison)).toBeNull();

    rerender(salle(true));
    act(() => analyste.focus());
    fireEvent.pointerDown(fermer);
    act(() => fermer.focus());
    fireEvent.pointerCancel(fermer);
    expect(screen.queryByText(raison)).toBeNull();
    act(() => analyste.focus());
    act(() => fermer.focus());
    expect(screen.queryByText(raison)).toBeNull();
  });

  it('montre aussi la parole du dirigeant pendant son intervention', () => {
    const ouvrir = vi.fn();
    const { rerender } = render(<SalleDebat places={places} onOuvrirFiche={ouvrir} vousParlez />);
    expect(bouton('Vous')).toHaveAccessibleName('Vous avez la parole');
    expect(within(bouton('Vous')).getByText('Avez la parole')).toBeVisible();
    rerender(<SalleDebat places={places} onOuvrirFiche={ouvrir} />);
    expect(bouton('Vous')).toHaveAccessibleName('Vous, À table');
  });

  it('garde les fiches utilisables si le décor manque', () => {
    const ouvrir = vi.fn();
    const { container } = render(<SalleDebat places={places} onOuvrirFiche={ouvrir} />);
    const decor = container.querySelector('picture img');
    expect(decor).toHaveAttribute('src', '/board/table.webp');
    expect(container.querySelector('source')).toHaveAttribute('srcset', '/board/table-mobile.webp');
    fireEvent.error(decor!);
    expect(container.querySelector('picture')).toBeNull();
    fireEvent.click(bouton('Stratège'));
    expect(ouvrir).toHaveBeenCalledWith('strategist');
  });

  it('remplace les médaillons par les noms si l’atlas manque en mode replié', () => {
    const ouvrir = vi.fn();
    const { container } = render(<SalleDebat places={places} onOuvrirFiche={ouvrir} />);
    fireEvent.click(screen.getByRole('button', { name: 'Replier la salle' }));
    const analyste = bouton('Analyste');
    act(() => analyste.focus());
    const atlas = container.querySelector('img[src="/prototype/therese-character-atlas-v1.png"]');
    expect(atlas).toBeInTheDocument();
    fireEvent.error(atlas!);
    expect(analyste).toHaveFocus();
    expect(screen.getByRole('button', { name: 'Voir la salle' })).toHaveAttribute('aria-expanded', 'false');
    for (const [id, personnage] of portraits) {
      const place = bouton(personnage);
      expect(place.querySelector('.salle-medaillon')).toBeNull();
      expect(within(place).getByText(personnage)).toBeVisible();
      expect(within(place).getByText('À table')).toBeVisible();
      fireEvent.click(place);
      expect(ouvrir).toHaveBeenLastCalledWith(id);
    }
    expect(within(bouton('Vous')).getByText('Vous')).toBeVisible();
  });

  it('nomme chaque état sans ajouter de second journal ni voler le focus', () => {
    const etats = ['table', 'reflexion', 'main', 'parole', 'absent'] as const;
    const libelles = ['À table', 'Réfléchit', 'Main levée', 'A la parole', 'Absent'];
    render(
      <SalleDebat
        places={places.map((p, i) => ({ ...p, etat: etats[i] ?? 'table' }))}
        onOuvrirFiche={vi.fn()}
      />
    );
    libelles.forEach((nom, i) => {
      const place = bouton(places[i].personnage);
      expect(place).toHaveAccessibleName(new RegExp(nom));
      expect(within(place).getByText(nom)).toBeVisible();
      expect(place).not.toHaveFocus();
    });
    expect(screen.queryByRole('log')).toBeNull();
    expect(screen.queryByRole('status')).toBeNull();
  });
});
