import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    // This tells Vite to put the finished website into the server folder
    outDir: "../server/static",
    // This ensures the folder is cleaned before every new build
    emptyOutDir: true,
  },
});