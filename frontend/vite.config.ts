import { defineConfig } from "vite";
import react from "@vitejs/plugin-react-swc";
import path from "path";
import { componentTagger } from "lovable-tagger";
import basicSsl from '@vitejs/plugin-basic-ssl';

// https://vitejs.dev/config/
export default defineConfig(({ mode }) => ({
  server: {
    host: "::",
    port: 8080,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/media': 'http://127.0.0.1:8000',
    }
  },
  plugins: [
    react(),
    basicSsl(),
    mode === "development" && componentTagger()
  ].filter(Boolean),
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  build: {
    // Increase chunk warning threshold so valid large chunks (like reports with pdf libs) don't flood CI
    chunkSizeWarningLimit: 1000,
    rollupOptions: {
      output: {
        // FIX: Previous config had a circular chunk (vendor→ui→vendor).
        // Restructured to break the cycle:
        //   - 'vendor'  → react core only (no UI libs that import react back)
        //   - 'radix'   → all @radix-ui/* packages (peer-depend on react but not lucide/framer)
        //   - 'motion'  → framer-motion (large, rarely changes)
        //   - 'icons'   → lucide-react (large icon set, rarely changes)
        //   - 'charts'  → recharts + d3 internals
        //   - 'utils'   → tiny utility libs
        manualChunks(id) {
          // React core — put first so nothing else pulls it into another chunk
          if (id.includes('node_modules/react/') ||
              id.includes('node_modules/react-dom/') ||
              id.includes('node_modules/react-router-dom/') ||
              id.includes('node_modules/scheduler/')) {
            return 'vendor';
          }
          // Radix UI — separate from icons/motion to avoid the circular dependency
          if (id.includes('node_modules/@radix-ui/')) {
            return 'radix';
          }
          // framer-motion — large, separate chunk
          if (id.includes('node_modules/framer-motion/')) {
            return 'motion';
          }
          // lucide-react — large icon bundle, tree-shaken at build time
          if (id.includes('node_modules/lucide-react/')) {
            return 'icons';
          }
          // Charts — recharts + its d3 dependencies
          if (id.includes('node_modules/recharts/') ||
              id.includes('node_modules/d3') ||
              id.includes('node_modules/victory-vendor/')) {
            return 'charts';
          }
          // Small utilities
          if (id.includes('node_modules/date-fns/') ||
              id.includes('node_modules/clsx/') ||
              id.includes('node_modules/tailwind-merge/') ||
              id.includes('node_modules/class-variance-authority/')) {
            return 'utils';
          }
        }
      }
    }
  }
}));
