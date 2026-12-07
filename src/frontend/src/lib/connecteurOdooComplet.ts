/**
 * 0.91, point 17 quater, suite (Ludo, carte val-2026-12-07-14, q2) : ouvrir
 * le catalogue des connecteurs sur le préréglage Odoo (`uvx mcp-server-odoo`),
 * le « connecteur complet », distinct du Pont Odoo qui ne vaut que pour
 * Odoo 19. Un seul geste, partagé par Rechercher et la fiche du Pont.
 */
import { usePanelStore } from '../stores/panelStore';

export function ouvrirLeConnecteurOdooComplet() {
  usePanelStore.getState().openSettings('tools', 'catalogueOdoo');
}
