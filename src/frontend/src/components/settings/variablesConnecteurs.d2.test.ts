/** 0.91, persona Bruno (D2) : jumeau de tests/test_091_variables_reservees_d2.py. */
import { describe, expect, it } from 'vitest';

import { erreurDesVariables } from './variablesConnecteurs';

describe('variables réservées, lot D2', () => {
  it.each([
    'NODE_OPTIONS', 'NODE_PATH', 'PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP',
    'UV_INDEX', 'UV_INDEX_URL', 'UV_EXTRA_INDEX_URL', 'UV_DEFAULT_INDEX',
    'PIP_INDEX_URL', 'PIP_EXTRA_INDEX_URL', 'NPM_CONFIG_REGISTRY', 'npm_config_registry',
  ])('%s est refusée en français', (nom) => {
    expect(erreurDesVariables([{ nom, valeur: 'x' }])).toBe(`La variable ${nom} est réservée : THÉRÈSE la fixe elle-même.`);
  });

  it('un nom ordinaire reste accepté', () => {
    expect(erreurDesVariables([{ nom: 'ODOO_URL', valeur: 'https://odoo.example' }])).toBeNull();
  });
});
