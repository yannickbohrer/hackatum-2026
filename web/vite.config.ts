import path from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// Static build: relative asset paths, so `faultline web` can drop dist/ next to report.json anywhere.
export default defineConfig({
  base: "./",
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(__dirname, "./src") } },
  // Dev only: the page's /api calls go to a running `faultline web --serve` (override with FAULTLINE_API).
  server: { proxy: { "/api": process.env.FAULTLINE_API ?? "http://127.0.0.1:8724" } },
})
