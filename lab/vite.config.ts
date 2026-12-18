import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    {
      name: "pine-license",
      async generateBundle() {
        const { readFile } = await import("node:fs/promises");
        this.emitFile({
          type: "asset",
          fileName: "pine-license.txt",
          source: await readFile("node_modules/pinets/LICENSE", "utf8"),
        });
      },
    },
  ],
  worker: { format: "es" },
  server: {
    host: "127.0.0.1",
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8765",
        changeOrigin: true,
        headers: { origin: "http://127.0.0.1:8765" },
      },
    },
  },
});
