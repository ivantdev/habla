import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

// Túnel para presentar desde otra red: mismo valor que lee la API (p. ej. https://abc.trycloudflare.com).
const publicOrigin = process.env.HABLA_PUBLIC_ORIGIN;
const allowedHosts = publicOrigin ? [new URL(publicOrigin).hostname] : [];
const proxy = {
  "/api/v1": { target: "http://127.0.0.1:8000", ws: true },
};

export default defineConfig({
  root: "web",
  server: {
    host: "127.0.0.1",
    port: 3000,
    strictPort: true,
    allowedHosts,
    fs: {
      allow: ["web", "contracts", "node_modules"].map((directory) =>
        fileURLToPath(new URL(directory, import.meta.url))),
    },
    proxy,
  },
  preview: {
    host: "127.0.0.1",
    port: 3000,
    strictPort: true,
    allowedHosts,
    proxy,
  },
});
