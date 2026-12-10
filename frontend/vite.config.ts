import path from "path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vitest/config"

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(import.meta.dirname, "./src"),
    },
  },
  test: {
    // Most tests are plain functions and need no browser. A test of a React
    // hook asks for one itself, with a `// @vitest-environment jsdom` comment.
    environment: "node",
  },
  server: {
    // In development the API runs separately (see docker-compose.dev.yml). Proxying its
    // routes keeps the app on a single origin, as in production where FastAPI serves both.
    proxy: {
      "/query": "http://localhost:8080",
      "/health": "http://localhost:8080",
      "/tts": "http://localhost:8080",
    },
  },
})
