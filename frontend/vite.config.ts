import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';

export default defineConfig(({ isSsrBuild }) => ({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, 'src'),
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:3000',
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: true,
    rollupOptions: isSsrBuild
      ? undefined
      : {
          output: {
            // React and the router change only when we upgrade them; the app
            // code changes every deploy. Separate chunks mean returning visitors
            // keep the framework cached across releases. Everything else
            // (three, livekit-client, page chunks) is split by dynamic import.
            manualChunks(id) {
              if (/node_modules\/(react|react-dom|react-router|react-router-dom|scheduler)\//.test(id)) return 'react';
            },
          },
        },
  },
}));
