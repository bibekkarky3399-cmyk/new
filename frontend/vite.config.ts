import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The UI always calls its own origin. In development Vite forwards those calls to the backend.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true, proxy: { '/api': 'http://127.0.0.1:8000' } },
})
