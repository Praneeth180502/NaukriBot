import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/health': 'http://127.0.0.1:8000',
      '/jobs': 'http://127.0.0.1:8000',
      '/stats': 'http://127.0.0.1:8000',
      '/skillgaps': 'http://127.0.0.1:8000',
      '/applications': 'http://127.0.0.1:8000',
      '/applied-jobs': 'http://127.0.0.1:8000',
      '/audit': 'http://127.0.0.1:8000',
      '/cache': 'http://127.0.0.1:8000',
    },
  },
})
