import { fileURLToPath } from 'node:url'
import { defineConfig, devices } from '@playwright/test'

const API_PORT = Number(process.env.E2E_API_PORT ?? 8001)
const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 5174)
const backendDir = fileURLToPath(new URL('../backend', import.meta.url))

const API_URL = `http://127.0.0.1:${API_PORT}`

// One backend is shared by every test and each test resets it, so tests run one at a time.
export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  timeout: 30_000,
  expect: { timeout: 10_000 },
  reporter: [['list']],
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    trace: 'retain-on-failure',
    ...devices['Desktop Chrome'],
  },
  webServer: [
    {
      command: `${process.env.E2E_PYTHON ?? '.venv/bin/python'} e2e_server.py`,
      cwd: backendDir,
      env: { E2E_API_PORT: String(API_PORT), MONGO_DB: 'medint_e2e' },
      url: `${API_URL}/api/health`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${WEB_PORT} --strictPort --bypass-lock`,
      env: { API_PROXY_TARGET: API_URL },
      url: `http://127.0.0.1:${WEB_PORT}`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
})
