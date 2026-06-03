/**
 * Dev: `npm run dev` — Vite serves the SPA on :3000 and proxies `/api` to Django (`http://127.0.0.1:8000`).
 * Prod: `npm run build` then Django `collectstatic` + `runserver` serves built assets under `/static/`.
 */
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwindcss()],
  base: mode === "production" ? "/static/" : "/",
  esbuild: mode === "production" ? { drop: ["console", "debugger"] } : undefined,
  build: {
    outDir: "build",
    emptyOutDir: true,
    chunkSizeWarningLimit: 700,
    rollupOptions: {
      output: {
        entryFileNames: "static/js/[name]-[hash].js",
        chunkFileNames: "static/js/[name].js",
        assetFileNames: "static/[ext]/[name][extname]",
      },
    },
  },
  server: {
    port: 3000,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
    },
  },
}));
