import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// API FastAPI lancée par `npm run dev:api` (ou `npm run dev`, qui lance les deux)
const API = 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    host: 'localhost', // accessible uniquement depuis cet ordinateur
    port: 5173,
    strictPort: true,
    // Toute requête /api/... part vers FastAPI : même origine pour le navigateur, pas de CORS à régler
    proxy: { '/api': API },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/setupTests.ts'],
  },
})
