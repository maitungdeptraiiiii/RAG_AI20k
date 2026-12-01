import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
export default defineConfig({
  base: "/contract-studio/",
  plugins: [react(), tailwindcss()],
  server: { proxy: { "/api": "http://127.0.0.1:8501" } },
  // Hai trang: Contract Studio (index.html) và "Thay đổi luật" (thay-doi-luat.html, server phục vụ ở /thay-doi-luat)
  build: { rollupOptions: { input: { main: "index.html", w05: "thay-doi-luat.html" } } },
});
