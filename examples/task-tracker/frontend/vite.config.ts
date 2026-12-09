import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const extraHosts = (process.env.PREVIEW_ALLOWED_HOSTS ?? "")
  .split(",")
  .map((h) => h.trim())
  .filter(Boolean);
const publicPort = process.env.PREVIEW_PUBLIC_PORT;

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "0.0.0.0",
    port: 5173,
    strictPort: true,
    allowedHosts: ["localhost", "127.0.0.1", ...extraHosts],
    hmr: publicPort ? { clientPort: Number(publicPort) } : true,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
