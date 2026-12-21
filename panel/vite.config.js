import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// During development, API calls go to the Python server on :8765.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://127.0.0.1:8765' } },
});
