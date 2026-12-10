import { getCurrentWindow } from '@tauri-apps/api/window';
import { isTauri } from './utils';

const SEUIL_DEPLACEMENT = 4;

function clicGaucheSurLaBarre(event: React.MouseEvent): boolean {
  return event.button === 0 && isTauri()
    && !(event.target as Element).closest('button, a, input, select, textarea, [role="button"]');
}

export function startWindowDrag(event: React.MouseEvent): void {
  if (event.detail !== 1 || !clicGaucheSurLaBarre(event)) return;
  const { screenX, screenY } = event;
  const suivi = new AbortController();
  const options = { signal: suivi.signal };
  const arreter = () => suivi.abort();

  // La capture native de la souris attend le glisser pour laisser passer le double-clic.
  window.addEventListener('mousemove', (mouvement) => {
    if (!(mouvement.buttons & 1)) {
      arreter();
      return;
    }
    const distance = Math.max(Math.abs(mouvement.screenX - screenX), Math.abs(mouvement.screenY - screenY));
    if (distance < SEUIL_DEPLACEMENT) return;
    arreter();
    void getCurrentWindow().startDragging().catch(() => undefined);
  }, options);
  window.addEventListener('mouseup', arreter, options);
  window.addEventListener('blur', arreter, options);
}

export function toggleWindowMaximize(event: React.MouseEvent): void {
  if (clicGaucheSurLaBarre(event)) {
    void getCurrentWindow().toggleMaximize().catch(() => undefined);
  }
}
