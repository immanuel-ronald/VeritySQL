import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests",
  workers: 1,
  timeout: 90000,
  expect: { timeout: 12000 },
  use: { channel: "chrome", baseURL: process.env.VERITY_TEST_RUNNING === "docker"
    ? "http://127.0.0.1:3010" : process.env.VERITY_TEST_RUNNING === "qwen"
      ? "http://127.0.0.1:3000" : "http://127.0.0.1:3019" },
  webServer: process.env.VERITY_TEST_RUNNING ? undefined : [
    {
      command:
        "..\\backend\\.venv\\Scripts\\python.exe -m uvicorn main:app --app-dir ../backend --host 127.0.0.1 --port 8000",
      env: { VERITY_STORE: "local" },
      url: "http://127.0.0.1:8000/health",
      timeout: 60000,
    },
    {
      command: "npm run start -- --hostname 127.0.0.1 --port 3019",
      url: "http://127.0.0.1:3019",
      timeout: 60000,
    },
  ],
});
