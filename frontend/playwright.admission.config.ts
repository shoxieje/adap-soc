import { defineConfig } from "@playwright/test"

export default defineConfig({
  testDir: "./tests",
  testMatch: "document-admission.spec.ts",
  outputDir: "../data/generated/kyc-browser-results",
  workers: 1,
  reporter: "list",
  use: { baseURL: "http://localhost:5179", headless: true },
  webServer: {
    command: "bunx vite --host 127.0.0.1 --port 5179 --strictPort",
    url: "http://localhost:5179",
    reuseExistingServer: false,
  },
})
