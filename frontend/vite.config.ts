import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { extensionZip } from './extension-zip.ts'

export default defineConfig({
  plugins: [react(), tailwindcss(), extensionZip()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: {
    port: 5173,
    host: true,
    proxy: { '^/(api|static)/': { target: process.env.API_PROXY ?? 'http://localhost:8000' } },
  },
})
