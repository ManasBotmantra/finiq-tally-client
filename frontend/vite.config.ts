import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import path from 'path';

// In dev, /api is proxied to the local Python service, so the UI and the
// service share one origin (same as when the backend later serves the build).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(__dirname, './src') } },
  server: {
    port: 5656,
    proxy: { '/api': 'http://127.0.0.1:8765' },
  },
});
