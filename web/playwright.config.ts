import { defineConfig } from "@playwright/test";
import { randomUUID } from "node:crypto";

// Puerto del panel de demostración (8001 por defecto; PANEL_PORT para correr junto a otro panel).
const puerto = process.env.PANEL_PORT || "8001";

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  fullyParallel: false,
  use: {
    baseURL: `http://127.0.0.1:${puerto}`,
    viewport: { width: 1440, height: 1000 },
    permissions: ["clipboard-read", "clipboard-write"],
    trace: "retain-on-failure",
  },
  webServer: {
    command: `${process.env.PYTHON_BIN || "python"} -m panel.api --demo --port ${puerto}`,
    cwd: "..",
    url: `http://127.0.0.1:${puerto}/api/health`,
    reuseExistingServer: false,
    env: {
      PANEL_DEMO_FILE: `/tmp/adaptia-browser-${randomUUID()}/config.json`,
    },
  },
});
