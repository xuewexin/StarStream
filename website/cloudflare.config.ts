import { defineConfig } from "cf/config";
import * as entrypoint from "./src/worker.js" with { type: "cf-worker" };

export default defineConfig({
  name: "starstream-site",
  compatibilityDate: "2026-12-25",
  observability: {
    enabled: true,
    traces: {
      enabled: true,
    },
  },
  worker: {
    entrypoint,
  },
});
