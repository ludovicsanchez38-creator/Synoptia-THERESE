import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import * as chrome from './windowChrome';

const fenetre = vi.hoisted(() => ({
  startDragging: vi.fn().mockResolvedValue(undefined),
  toggleMaximize: vi.fn().mockResolvedValue(undefined),
}));

vi.mock('@tauri-apps/api/window', () => ({ getCurrentWindow: () => fenetre }));

afterEach(() => {
  fireEvent.mouseUp(window);
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

function barreDeTitre(tauri = true) {
  if (tauri) vi.stubGlobal('__TAURI__', {});
  render(
    <header onMouseDown={chrome.startWindowDrag} onDoubleClick={chrome.toggleWindowMaximize}>
      <span>THÉRÈSE</span>
      <button><span>Rechercher</span></button>
    </header>,
  );
}

describe('Barre de titre', () => {
  it('agrandit ou restaure au double-clic en laissant les deux clics se terminer', () => {
    barreDeTitre();
    const titre = screen.getByText('THÉRÈSE');

    for (const detail of [1, 2]) {
      fireEvent.mouseDown(titre, { button: 0, detail });
      fireEvent.mouseUp(titre, { button: 0, detail });
    }
    fireEvent.doubleClick(titre, { button: 0, detail: 2 });

    expect(fenetre.toggleMaximize).toHaveBeenCalledTimes(1);
    expect(fenetre.startDragging).not.toHaveBeenCalled();
  });

  it('déplace la fenêtre une seule fois après le début du glisser', () => {
    barreDeTitre();
    const titre = screen.getByText('THÉRÈSE');

    fireEvent.mouseDown(titre, { button: 0, detail: 1, screenX: 100, screenY: 100 });
    fireEvent.mouseMove(window, { buttons: 1, screenX: 102, screenY: 100 });
    expect(fenetre.startDragging).not.toHaveBeenCalled();

    fireEvent.mouseMove(window, { buttons: 1, screenX: 106, screenY: 106 });
    fireEvent.mouseMove(window, { buttons: 1, screenX: 114, screenY: 114 });

    expect(fenetre.startDragging).toHaveBeenCalledTimes(1);
    expect(fenetre.toggleMaximize).not.toHaveBeenCalled();
  });

  it('arrête le suivi après un clic simple', () => {
    barreDeTitre();
    const titre = screen.getByText('THÉRÈSE');

    fireEvent.mouseDown(titre, { button: 0, detail: 1 });
    fireEvent.mouseUp(titre, { button: 0, detail: 1 });
    fireEvent.mouseMove(window, { buttons: 1, screenX: 12, screenY: 14 });

    expect(fenetre.startDragging).not.toHaveBeenCalled();
  });

  it('laisse les commandes interactives et le clic droit à leur propre traitement', () => {
    barreDeTitre();
    const commande = screen.getByText('Rechercher');
    const titre = screen.getByText('THÉRÈSE');

    fireEvent.mouseDown(commande, { button: 0, detail: 1 });
    fireEvent.mouseMove(window, { buttons: 1, screenX: 12, screenY: 14 });
    fireEvent.doubleClick(commande, { button: 0 });
    fireEvent.mouseDown(titre, { button: 2, detail: 1 });
    fireEvent.doubleClick(titre, { button: 2 });

    expect(fenetre.startDragging).not.toHaveBeenCalled();
    expect(fenetre.toggleMaximize).not.toHaveBeenCalled();
  });

  it('laisse la fenêtre au navigateur hors Tauri', () => {
    barreDeTitre(false);
    const titre = screen.getByText('THÉRÈSE');

    fireEvent.mouseDown(titre, { button: 0, detail: 1 });
    fireEvent.mouseMove(window, { buttons: 1, screenX: 12, screenY: 14 });
    fireEvent.doubleClick(titre, { button: 0 });

    expect(fenetre.startDragging).not.toHaveBeenCalled();
    expect(fenetre.toggleMaximize).not.toHaveBeenCalled();
  });
});
