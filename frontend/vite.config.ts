import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

// The browser calls /api on the Vite dev server, which forwards it to FastAPI.
// Front and API then share one origin, so the API needs no CORS settings.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "");
  return {
    plugins: [react(), tailwindcss()],
    server: {
      proxy: {
        "/api": env.VITE_API_TARGET || "http://localhost:8000",
      },
    },
  };
});
