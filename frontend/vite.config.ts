/// <reference types="vitest" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Bind to the IPv4 loopback explicitly: on Windows "localhost" can resolve to IPv6 ::1,
// and a server bound only to ::1 looks broken to anything (browser, probe, proxy) that dials 127.0.0.1.
const api = process.env.VITE_API_PROXY || "http://127.0.0.1:8000";

export default defineConfig({
  base: process.env.GITHUB_ACTIONS === "true" ? "/HealthTrack/" : "/",
  plugins: [react()],
  server: { port: 5173, strictPort: true, host: "127.0.0.1", proxy: { "/api": api, "/docs": api, "/openapi.json": api } },
  test: { environment: "jsdom", globals: true, setupFiles: ["./src/test/setup.ts"], css: false },
});
