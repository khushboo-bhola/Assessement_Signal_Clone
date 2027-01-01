import { defineConfig } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { randomBytes, randomUUID } from "node:crypto";

const origin = "http://127.0.0.1:3137";
const api = "http://127.0.0.1:8137";
const backendPython =
  process.platform === "win32"
    ? ".\\.venv\\Scripts\\python.exe"
    : "./.venv/bin/python";
const directory = (process.env.CHAT_E2E_DIR ??= resolve(
  ".next-e2e",
  "fixtures",
  randomUUID(),
));
mkdirSync(directory, { recursive: true });
export default defineConfig({
  testDir: "./e2e",
  // The test server and browser identities are shared by the seeded accounts.
  workers: 1,
  timeout: 60000,
  use: { baseURL: origin, channel: process.env.CHROME_CHANNEL || undefined },
  webServer: [
    {
      cwd: "../backend",
      command: `${backendPython} -m alembic upgrade head && ${backendPython} -m uvicorn tests.browser_server:app --host 127.0.0.1 --port 8137 --ws-max-size 147456 --no-access-log`,
      env: {
        APP_ENV: "test",
        SECRET_KEY: randomBytes(32).toString("hex"),
        DATABASE_URL: "sqlite:///" + join(directory, "test.db"),
        UPLOAD_DIR: join(directory, "uploads"),
        MEDIA_STORAGE: "filesystem",
        ALLOWED_ORIGINS: origin,
      },
      url: api + "/ready",
    },
    {
      command: "npm run dev -- --hostname 127.0.0.1 --port 3137",
      env: {
        NEXT_PUBLIC_API_URL: api,
        NEXT_TELEMETRY_DISABLED: "1",
      },
      url: origin,
    },
  ],
});
