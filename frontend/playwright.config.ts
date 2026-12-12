import { defineConfig } from "@playwright/test";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const localPython = resolve(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const python = process.env.SCOUT_TEST_PYTHON || (existsSync(localPython) ? localPython : "python");
const port = Number(process.env.SCOUT_TEST_PORT ?? 8719);
const baseURL = `http://127.0.0.1:${port}`;
const engine = process.env.SCOUT_TEST_BROWSER;
const otherEngine = engine === "firefox" || engine === "webkit" ? engine : undefined;
const channel = process.env.SCOUT_BROWSER_CHANNEL || "chrome";

export default defineConfig({
  testDir: "./e2e",
  outputDir: `../output/playwright/test-results/${otherEngine ?? channel}`,
  workers: 1,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL,
    browserName: otherEngine ?? "chromium",
    channel: otherEngine || channel === "bundled" ? undefined : channel,
    launchOptions: otherEngine ? undefined : { args: ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"] },
    reducedMotion: "reduce",
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  webServer: {
    command: `"${python}" -m uvicorn scout.api:app --host 127.0.0.1 --port ${port} --no-proxy-headers`,
    cwd: root,
    url: baseURL,
    env: { SCOUT_DATA_DIR: `tmp/react-e2e-${port}` },
    reuseExistingServer: false,
  },
});
