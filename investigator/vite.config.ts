import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// Investigator PWA. Independent of the admin app (frontend/); both talk to the same backend.
// The API is proxied in dev (5174) and in `vite preview` (4174, used to test the service worker).
const target = process.env.VITE_PROXY_TARGET || 'http://localhost:8000';
const api = { '/api': { target, changeOrigin: true } };

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { port: 5174, proxy: api },
  // `vite preview` can be shared with a phone through an HTTPS tunnel (e.g. a Cloudflare quick tunnel), so it only
  // forwards the investigator API (all this app uses); the admin endpoints are not reachable through it.
  preview: {
    port: 4174,
    proxy: { '/api/investigator': { target, changeOrigin: true } },
    allowedHosts: ['.trycloudflare.com'],
  },
  build: { chunkSizeWarningLimit: 700 },
});
