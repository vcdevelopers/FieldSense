
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react-swc";
import path from "path";
import fs from "node:fs";
import os from "node:os";
import { componentTagger } from "lovable-tagger";
import basicSsl from "@vitejs/plugin-basic-ssl";

// Local trusted HTTPS certificates
const certDir = path.join(
  os.homedir(),
  ".config",
  "fieldsense-certs"
);

const certPath = path.join(certDir, "cert.pem");
const keyPath = path.join(certDir, "key.pem");

const hasLocalCerts =
  fs.existsSync(certPath) &&
  fs.existsSync(keyPath);

// https://vitejs.dev/config/
export default defineConfig(({ mode }) => ({
  server: {
    host: "::",
    port: 8080,

    // Use trusted local certificates when available
    https: hasLocalCerts
      ? {
          key: fs.readFileSync(keyPath),
          cert: fs.readFileSync(certPath),
        }
      : undefined,

    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/media": "http://127.0.0.1:8000",
    },
  },

  plugins: [
    react(),

    // Preserve existing SSL behavior for other developers
    !hasLocalCerts && basicSsl(),

    mode === "development" && componentTagger(),
  ].filter(Boolean),

  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },

  build: {
    // Increase chunk warning threshold so valid large chunks
    // (like reports with pdf libs) don't flood CI
    chunkSizeWarningLimit: 1000,

    rollupOptions: {
      output: {
        // FIX: Previous config had a circular chunk
        // (vendor→ui→vendor).
        // Restructured to break the cycle:
        // - 'vendor' → react core only
        // - 'radix'  → all @radix-ui/* packages
        // - 'motion' → framer-motion
        // - 'icons'  → lucide-react
        // - 'charts' → recharts + d3 internals
        // - 'utils'  → tiny utility libs

        manualChunks(id) {
          // React core
          if (
            id.includes("node_modules/react/") ||
            id.includes("node_modules/react-dom/") ||
            id.includes("node_modules/react-router-dom/") ||
            id.includes("node_modules/scheduler/")
          ) {
            return "vendor";
          }

          // Radix UI
          if (id.includes("node_modules/@radix-ui/")) {
            return "radix";
          }

          // Framer Motion
          if (id.includes("node_modules/framer-motion/")) {
            return "motion";
          }

          // Lucide icons
          if (id.includes("node_modules/lucide-react/")) {
            return "icons";
          }

          // Charts
          if (
            id.includes("node_modules/recharts/") ||
            id.includes("node_modules/d3") ||
            id.includes("node_modules/victory-vendor/")
          ) {
            return "charts";
          }

          // Small utilities
          if (
            id.includes("node_modules/date-fns/") ||
            id.includes("node_modules/clsx/") ||
            id.includes("node_modules/tailwind-merge/") ||
            id.includes("node_modules/class-variance-authority/")
          ) {
            return "utils";
          }
        },
      },
    },
  },
}));
