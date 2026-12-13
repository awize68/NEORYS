import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// En Docker, l'API est joignable sous le nom de service « backend ».
const apiTarget = process.env.NEORYS_API_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: true,
    port: 5173,
    proxy: { "/api": { target: apiTarget, changeOrigin: true } },
    // Sous Windows + WSL2, les fichiers montés depuis Windows ne déclenchent pas d'événements :
    // CHOKIDAR_USEPOLLING=true active la scrutation (voir README).
    watch: { usePolling: process.env.CHOKIDAR_USEPOLLING === "true", interval: 300 },
  },
});
