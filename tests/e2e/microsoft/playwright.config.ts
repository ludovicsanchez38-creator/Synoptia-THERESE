import { defineConfig, devices } from '@playwright/test';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { BACKEND_URL, E2E_BACKEND_PORT } from '../stories/helpers/backend';

const depot = fileURLToPath(new URL('../../../', import.meta.url));
const frontend = process.env.THERESE_E2E_FRONTEND_PORT;
if (!process.env.THERESE_E2E_PORT || !frontend || !process.env.THERESE_E2E_MICROSOFT_TRACES) {
  throw new Error('Indique les deux ports jetables et THERESE_E2E_MICROSOFT_TRACES.');
}
const url = `http://127.0.0.1:${Number(frontend)}`;
const traces = process.env.THERESE_E2E_MICROSOFT_TRACES;

export default defineConfig({
  testDir: '.',
  testMatch: '**/*.spec.ts',
  outputDir: resolve(traces, 'resultats'),
  workers: 1,
  reporter: [['list'], ['junit', { outputFile: resolve(traces, 'junit.xml') }]],
  use: {
    ...devices['Desktop Chrome'],
    baseURL: url,
    viewport: { width: 1280, height: 900 },
    permissions: ['clipboard-read', 'clipboard-write'],
    screenshot: 'only-on-failure',
  },
  webServer: [
    {
      command: `.venv/bin/python tests/e2e/microsoft/double.py ${E2E_BACKEND_PORT}`,
      cwd: depot,
      url: `${BACKEND_URL}/health`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        THERESE_ENV: 'test',
        THERESE_SKIP_SERVICES: '1',
        THERESE_SONDE_CATALOGUE: 'off',
        THERESE_DB_KEY: 'ad'.repeat(32),
        OLLAMA_BASE_URL: 'http://127.0.0.1:9',
      },
    },
    {
      command: `src/frontend/node_modules/.bin/vite src/frontend --host 127.0.0.1 --port ${Number(frontend)} --strictPort`,
      cwd: depot,
      url,
      reuseExistingServer: false,
      timeout: 60_000,
      env: { VITE_THERESE_BACKEND_PORT: String(E2E_BACKEND_PORT) },
    },
  ],
});
