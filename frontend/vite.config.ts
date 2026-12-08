import path from "path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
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
