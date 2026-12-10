/**
 * MODULE: vite.config.ts
 *
 * Purpose:
 *     Vite build and dev-server config.
 *
 * Responsibilities:
 *     - Enable the React plugin (JSX and fast refresh).
 *     - Run the dev server on port 5173, the origin the backend's CORS and
 *       Origin checks allow.
 */

import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173
  }
});
