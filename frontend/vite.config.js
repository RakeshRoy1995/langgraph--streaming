import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  // Where the Python backend (ai/server.py) runs.
  const backend = env.BACKEND_URL || "http://127.0.0.1:8000";

  return {
    plugins: [react()],
    server: {
      port: 5173,
      // Forward API calls to the backend so the browser sees one origin (no CORS needed).
      proxy: {
        "/chat": { target: backend, changeOrigin: true },
        "/health": { target: backend, changeOrigin: true },
        "/products": { target: backend, changeOrigin: true },
      },
    },
  };
});
